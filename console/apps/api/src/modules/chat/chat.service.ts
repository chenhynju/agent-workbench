import {
  Injectable,
  NotFoundException,
  BadRequestException,
  ConflictException,
  BadGatewayException,
  HttpException,
  Logger,
} from '@nestjs/common';
import { Prisma } from '@prisma/client';
import { randomUUID } from 'node:crypto';
import { PrismaService, TxClient } from '../../prisma/prisma.service';
import { RealtimeEventsService } from '../realtime/realtime-events.service';
import { AuditService, BusinessType } from '../audit/audit.service';
import { completedHistory, inputBudget, requestCompletion } from './completion';
import type { HistoryMessage, CompletionResult } from './completion';

const MAX_INFLIGHT_PER_ORG = 4;
type AuditContext = { traceId: string; ip?: string };

interface PreparedTurn {
  session: { id: string; title: string };
  provider: { slug: string; baseUrl: string; envKey: string };
  model: {
    slug: string;
    maxOutputTokens: number;
    pricePerMTokIn: Prisma.Decimal | null;
    pricePerMTokOut: Prisma.Decimal | null;
  };
  history: HistoryMessage[];
  usageId: string;
  tokensInBudget: number;
}

function startOfMonth(d = new Date()): Date {
  return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1));
}

@Injectable()
export class ChatService {
  private readonly logger = new Logger(ChatService.name);

  constructor(
    private readonly prisma: PrismaService,
    private readonly realtime: RealtimeEventsService,
    private readonly audit: AuditService,
  ) {}

  private record(tx: TxClient, organizationId: string, userId: string, id: string,
    businessType: BusinessType, context: AuditContext, after?: unknown) {
    return this.audit.record(tx, { organizationId, actorId: userId, resourceId: id,
      resourceType: 'ChatSession', title: 'Playground', action: 'playground:use', businessType,
      ...context, after });
  }

  createSession(organizationId: string, userId: string, modelId: string, context: AuditContext = { traceId: randomUUID() }) {
    return this.prisma.withOrgUser(organizationId, userId, async (tx) => {
      const model = await tx.aiModel.findFirst({
        where: { id: modelId, status: 'NORMAL', provider: { status: 'NORMAL' } },
        include: { provider: { select: { envKey: true } } },
      });
      if (!model) {
        throw new BadRequestException({ code: 'MODEL_NOT_FOUND', message: '模型不存在或已下线' });
      }
      if (!process.env[model.provider.envKey]?.trim()) {
        throw new BadRequestException({ code: 'MODEL_UNAVAILABLE', message: '该模型尚未配置服务端密钥，请选择其他模型' });
      }
      const now = new Date();
      const session = await tx.chatSession.create({
        data: {
          organizationId,
          userId,
          modelId,
          title: `新会话 ${now.getMonth() + 1}-${now.getDate()} ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`,
        },
        include: { model: { include: { provider: true } } },
      });
      await this.record(tx, organizationId, userId, session.id, BusinessType.INSERT, context, { modelId });
      return session;
    });
  }

  listSessions(organizationId: string, userId: string) {
    return this.prisma.withOrgUser(organizationId, userId, (tx) =>
      tx.chatSession.findMany({
        where: { organizationId, userId },
        orderBy: { lastMessageAt: 'desc' },
        take: 100,
        include: {
          model: { select: { slug: true, name: true, provider: { select: { slug: true, name: true } } } },
          _count: { select: { messages: true } },
        },
      }),
    );
  }

  async listMessages(organizationId: string, userId: string, sessionId: string) {
    return this.prisma.withOrgUser(organizationId, userId, async (tx) => {
      const session = await tx.chatSession.findFirst({
        where: { id: sessionId, organizationId, userId },
        select: { id: true },
      });
      if (!session) throw new NotFoundException({ code: 'SESSION_NOT_FOUND', message: '会话不存在' });
      return tx.chatMessage.findMany({
        where: { sessionId },
        orderBy: { createdAt: 'asc' },
      });
    });
  }

  async deleteSession(organizationId: string, userId: string, sessionId: string, context: AuditContext = { traceId: randomUUID() }) {
    return this.prisma.withOrgUser(organizationId, userId, async (tx) => {
      await tx.$queryRaw`SELECT id FROM org_organization WHERE id = ${organizationId} FOR UPDATE`;
      const deleted = await tx.chatSession.deleteMany({
        where: { id: sessionId, organizationId, userId },
      });
      if (deleted.count === 0) {
        throw new NotFoundException({ code: 'SESSION_NOT_FOUND', message: '会话不存在' });
      }
      await this.record(tx, organizationId, userId, sessionId, BusinessType.DELETE, context);
      return { ok: true };
    });
  }

  renameSession(organizationId: string, userId: string, sessionId: string, title: string, context: AuditContext = { traceId: randomUUID() }) {
    return this.prisma.withOrgUser(organizationId, userId, async (tx) => {
      const existing = await tx.chatSession.findFirst({
        where: { id: sessionId, organizationId, userId },
      });
      if (!existing) throw new NotFoundException({ code: 'SESSION_NOT_FOUND', message: '会话不存在' });
      const updated = await tx.chatSession.update({ where: { id: sessionId }, data: { title } });
      await this.record(tx, organizationId, userId, sessionId, BusinessType.UPDATE, context, { title });
      return updated;
    });
  }

  /**
   * 发送一条消息并同步取回模型回复（OpenAI Chat Completions 兼容协议）。
   * 阶段1（事务）：锁组织行 → 校验会话/配额 → 预占流水 + 用户消息；
   * 阶段2（事务外）：调用供应商，避免长事务；
   * 阶段3（事务）：结算流水（不依赖会话仍存在）+ 助手消息，失败也留痕。
   */
  async sendMessage(
    organizationId: string,
    userId: string,
    sessionId: string,
    content: string,
    context: AuditContext = { traceId: randomUUID() },
  ) {
    const prepared = await this.prisma.withOrgUser(organizationId, userId, async (tx) => {
      // Serialize admission/settlement/deletion only; never hold this lock during fetch.
      await tx.$queryRaw`SELECT id FROM org_organization WHERE id = ${organizationId} FOR UPDATE`;
      const session = await tx.chatSession.findFirst({
        where: { id: sessionId, organizationId, userId },
        include: { model: { include: { provider: true } } },
      });
      if (!session) {
        throw new NotFoundException({ code: 'SESSION_NOT_FOUND', message: '会话不存在' });
      }
      if (session.model.status === 'DISABLED' || session.model.provider.status === 'DISABLED') {
        throw new BadRequestException({ code: 'MODEL_OFFLINE', message: '模型已下线，请新建会话选择其他模型' });
      }

      // A crashed API process must not leave a session/concurrency slot busy forever.
      // Keep the budget held: only provider reconciliation can safely release it.
      await tx.usageRecord.updateMany({
        where: { organizationId, status: 'PENDING', createdAt: { lt: new Date(Date.now() - 5 * 60_000) } },
        data: { status: 'UNKNOWN', error: '调用未完成，需核对供应商用量', completedAt: new Date() },
      });

      const busy = await tx.usageRecord.findFirst({
        where: { organizationId, sessionId, status: 'PENDING' }, select: { id: true },
      });
      if (busy) throw new ConflictException({ code: 'SESSION_BUSY', message: '当前会话正在生成回复，请稍后重试' });
      const inflight = await tx.usageRecord.count({ where: { organizationId, status: 'PENDING' } });
      if (inflight >= MAX_INFLIGHT_PER_ORG) {
        throw new HttpException({ code: 'TOO_MANY_CALLS', message: '组织同时调用数已达上限，请稍后重试' }, 429);
      }

      // Completed usage + all unresolved reservations, including those from earlier months.
      const org = await tx.organization.findUnique({
        where: { id: organizationId },
        select: { monthlyTokenQuota: true },
      });
      let remaining: bigint | null = null;
      if (org && org.monthlyTokenQuota > 0n) {
        const agg = await tx.usageRecord.aggregate({
          where: { organizationId, status: { in: ['SUCCEEDED', 'FAILED'] }, createdAt: { gte: startOfMonth() } },
          _sum: { tokensIn: true, tokensOut: true },
        });
        const pending = await tx.usageRecord.aggregate({
          where: { organizationId, status: { in: ['PENDING', 'UNKNOWN'] } },
          _sum: { reservedTokens: true },
        });
        const used = BigInt((agg._sum.tokensIn ?? 0) + (agg._sum.tokensOut ?? 0));
        remaining = org.monthlyTokenQuota - used - (pending._sum.reservedTokens ?? 0n);
        if (remaining <= 0n) {
          throw new HttpException(
            { code: 'QUOTA_EXCEEDED', message: '本月 Token 配额已用完，请联系管理员调整' },
            429,
          );
        }
      }

      const recent = await tx.chatMessage.findMany({
        where: { sessionId, role: { in: ['USER', 'ASSISTANT'] } },
        orderBy: [{ createdAt: 'desc' }, { id: 'desc' }],
        take: 40,
        select: { role: true, content: true, error: true },
      });
      const system = await tx.chatMessage.findFirst({
        where: { sessionId, role: 'SYSTEM', error: null },
        orderBy: [{ createdAt: 'desc' }, { id: 'desc' }], select: { role: true, content: true },
      });
      const history = completedHistory(recent.reverse());
      const messages = () => [...(system ? [system] : []), ...history, { role: 'USER' as const, content }];
      let tokensInBudget = inputBudget(messages());
      const budgetLimit = Math.min(session.model.contextWindow - 1,
        remaining === null ? Number.MAX_SAFE_INTEGER : Number(remaining > BigInt(Number.MAX_SAFE_INTEGER) ? BigInt(Number.MAX_SAFE_INTEGER) : remaining) - 1);
      while (history.length && tokensInBudget > budgetLimit) {
        history.splice(0, 2);
        tokensInBudget = inputBudget(messages());
      }
      if (tokensInBudget > budgetLimit) {
        throw new BadRequestException({ code: remaining === null ? 'CONTEXT_TOO_LARGE' : 'TOKEN_BUDGET_EXCEEDED',
          message: '消息超出可用上下文或剩余配额，请缩短消息' });
      }
      const maxOutputTokens = Math.min(session.model.maxOutputTokens,
        session.model.contextWindow - tokensInBudget,
        remaining === null ? Number.MAX_SAFE_INTEGER : Number(remaining - BigInt(tokensInBudget)));
      if (maxOutputTokens < 1) throw new BadRequestException({ code: 'MODEL_CONFIG_INVALID', message: '模型 Token 配置无效' });

      const usage = await tx.usageRecord.create({ data: {
        organizationId, userId, sessionId,
        providerSlug: session.model.provider.slug, modelSlug: session.model.slug,
        tokensIn: 0, tokensOut: 0, success: false, status: 'PENDING',
        reservedTokens: BigInt(tokensInBudget + maxOutputTokens),
      } });

      await tx.chatMessage.create({ data: { sessionId, role: 'USER', content } });
      await tx.chatSession.update({
        where: { id: sessionId },
        data: {
          lastMessageAt: new Date(),
          // 首轮对话用提问内容做会话标题
          ...(recent.length === 0 ? { title: content.slice(0, 24) } : {}),
        },
      });
      await this.record(tx, organizationId, userId, sessionId, BusinessType.INSERT, context, { usageId: usage.id, status: 'PENDING' });

      return {
        session: { id: session.id, title: session.title },
        provider: {
          slug: session.model.provider.slug,
          baseUrl: session.model.provider.baseUrl,
          envKey: session.model.provider.envKey,
        },
        model: {
          slug: session.model.slug,
          maxOutputTokens,
          pricePerMTokIn: session.model.pricePerMTokIn,
          pricePerMTokOut: session.model.pricePerMTokOut,
        },
        history: system ? [system, ...history] : history,
        usageId: usage.id,
        tokensInBudget,
      } satisfies PreparedTurn;
    });

    // -------- 阶段2：调用上游（不持有数据库事务） --------
    const startedAt = Date.now();
    const apiKey = process.env[prepared.provider.envKey];
    const result: CompletionResult = apiKey
      ? await requestCompletion(`${prepared.provider.baseUrl.replace(/\/$/, '')}/chat/completions`, apiKey, {
        model: prepared.model.slug, max_tokens: prepared.model.maxOutputTokens,
        messages: [...prepared.history.map((m) => ({ role: m.role.toLowerCase(), content: m.content })), { role: 'user', content }],
      })
      : { content: '', tokensIn: null, tokensOut: null, error: '服务端未配置供应商密钥', uncertain: false };
    if (result.error) this.logger.warn(`LLM upstream ${prepared.provider.slug} failed: ${result.error}`);

    // -------- 阶段3：落助手消息与用量流水 --------
    const latencyMs = Date.now() - startedAt;
    const success = result.error === null;
    // Missing usage must never produce a free successful call. Charge the reserved budget and label it.
    const usageEstimated = success && result.tokensIn === null;
    const tokensIn = result.tokensIn ?? (usageEstimated ? prepared.tokensInBudget : 0);
    const tokensOut = result.tokensOut ?? (usageEstimated ? prepared.model.maxOutputTokens : 0);
    let cost: Prisma.Decimal | null = null;
    if (success || result.tokensIn !== null) {
      const priceIn = prepared.model.pricePerMTokIn;
      const priceOut = prepared.model.pricePerMTokOut;
      if (priceIn || priceOut) {
        cost = new Prisma.Decimal(tokensIn)
          .mul(priceIn ?? 0)
          .add(new Prisma.Decimal(tokensOut).mul(priceOut ?? 0))
          .div(1_000_000);
      }
    }

    const assistantMessage = await this.prisma.withOrgUser(organizationId, userId, async (tx) => {
      await tx.$queryRaw`SELECT id FROM org_organization WHERE id = ${organizationId} FOR UPDATE`;
      const session = await tx.chatSession.findFirst({ where: { id: sessionId, organizationId, userId }, select: { id: true } });
      // The usage row was committed before fetch. Settlement survives session deletion.
      await tx.usageRecord.updateMany({
        where: { id: prepared.usageId, organizationId, status: { in: ['PENDING', 'UNKNOWN'] } },
        data: { tokensIn, tokensOut, cost, success, usageEstimated,
          status: result.uncertain ? 'UNKNOWN' : success ? 'SUCCEEDED' : 'FAILED',
          reservedTokens: result.uncertain ? undefined : 0n,
          error: result.error, completedAt: new Date() },
      });
      await this.record(tx, organizationId, userId, sessionId, BusinessType.UPDATE, context,
        { usageId: prepared.usageId, success, uncertain: result.uncertain, usageEstimated });
      if (!session) return null;
      return tx.chatMessage.create({
        data: {
          sessionId,
          role: 'ASSISTANT',
          content: result.content || result.error || '调用失败',
          tokensIn: success || result.tokensIn !== null ? tokensIn : null,
          tokensOut: success || result.tokensOut !== null ? tokensOut : null,
          latencyMs,
          error: result.error,
        },
      });
    });

    this.realtime.emitToUser(userId, 'ai:message:completed', {
      sessionId,
      messageId: assistantMessage?.id ?? null,
      success,
    });

    if (!success) {
      throw new BadGatewayException({ code: 'AI_PROVIDER_ERROR', message: result.error });
    }
    return assistantMessage ?? { sessionDeleted: true, usageId: prepared.usageId };
  }
}
