import {
  Injectable,
  ConflictException,
  UnauthorizedException,
  ForbiddenException,
  BadRequestException,
  HttpException,
  HttpStatus,
  Logger,
} from '@nestjs/common';
import { JwtService } from '@nestjs/jwt';
import { ConfigService } from '@nestjs/config';
import * as bcrypt from 'bcryptjs';
import { createHash } from 'crypto';
import { nanoid } from 'nanoid';
import { Prisma } from '@prisma/client';
import { PrismaService } from '../../prisma/prisma.service';
import { RegisterDto } from './dto/register.dto';
import { LoginDto } from './dto/login.dto';
import { OAuthService } from './oauth.service';
import { ProvisioningService } from '../provisioning/provisioning.service';
import { AuditService, BusinessType } from '../audit/audit.service';
import { MailService } from '../mail/mail.service';

type ProviderKey = 'google' | 'github';

@Injectable()
export class AuthService {
  private readonly logger = new Logger(AuthService.name);

  constructor(
    private readonly prisma: PrismaService,
    private readonly jwt: JwtService,
    private readonly config: ConfigService,
    private readonly oauth: OAuthService,
    private readonly provisioning: ProvisioningService,
    private readonly audit: AuditService,
    private readonly mail: MailService,
  ) {}

  /** 邮箱注册：创建用户 + 开通组织（克隆模板角色），注册人为 OWNER */
  async register(dto: RegisterDto, meta: RequestMeta) {
    dto.email = dto.email.trim().toLowerCase();
    if (Buffer.byteLength(dto.password, 'utf8') > 72) throw new BadRequestException('密码的 UTF-8 编码不能超过 72 字节');
    if (process.env.NODE_ENV === 'production' && dto.password.length < 12) throw new BadRequestException('生产账户密码至少需要 12 个字符');
    if (process.env.NODE_ENV === 'production' && !this.mail.isLive) throw new HttpException('邮箱注册暂未开放，请联系管理员', HttpStatus.SERVICE_UNAVAILABLE);
    await this.limitPublicAction('register-email', dto.email, 3, 900);
    await this.limitPublicAction('register-ip', meta.ip || 'unknown', 20, 900);
    const exists = await this.prisma.user.findUnique({ where: { email: dto.email } });
    if (exists) {
      throw new ConflictException({ code: 'EMAIL_EXISTS', message: '该邮箱已注册' });
    }

    const passwordHash = await bcrypt.hash(dto.password, 12);
    const orgName = dto.organizationName || `${dto.name} 的组织`;

    let result;
    try { result = await this.prisma.provision(async (tx) => {
      const u = await tx.user.create({
        data: { email: dto.email, passwordHash, name: dto.name },
      });

      // 依赖 DB 唯一约束处理 slug 冲突（RLS 下事务内无法预读其他组织）
      const org = await this.createOrgWithUniqueSlug(tx, orgName);

      // 切换事务的组织上下文，后续租户写入受 RLS WITH CHECK 校验
      await tx.$executeRaw`SELECT set_config('app.current_org_id', ${org.id}, true)`;

      const roleMap = await this.provisioning.cloneTemplateRoles(tx, org.id);

      const membership = await tx.membership.create({
        data: { organizationId: org.id, userId: u.id, status: 'ACTIVE' },
      });
      await tx.membershipRole.create({
        data: { membershipId: membership.id, roleId: roleMap.get('OWNER')! },
      });

      await this.audit.record(tx, {
        organizationId: org.id,
        actorId: u.id,
        title: '组织注册',
        businessType: BusinessType.INSERT,
        action: 'auth:register',
        resourceType: 'Organization',
        resourceId: org.id,
        after: { organizationName: org.name, owner: u.email },
        traceId: meta.traceId,
        ip: meta.ip,
        requestMethod: 'POST',
      });

      return { u, org };
    }); } catch (error) {
      // Handle unique races only after the transaction has rolled back.
      if (error instanceof Prisma.PrismaClientKnownRequestError && error.code === 'P2002') {
        throw new ConflictException({ code: 'REGISTRATION_CONFLICT', message: '账号或工作区已存在，请登录或重新发送验证邮件' });
      }
      throw error;
    }

    // Production always requires verification; local development can opt out.
    if (!this.isEmailVerifyRequired()) {
      await this.prisma.user.update({
        where: { id: result.u.id },
        data: { emailVerifiedAt: new Date() },
      });
      return {
        email: result.u.email,
        requireEmailVerification: false,
        ...(await this.issueToken(result.u)),
      };
    }
    const issued = await this.issueVerification(result.u);
    return {
      email: result.u.email,
      requireEmailVerification: true,
      emailSent: issued.sent,
      emailProvider: issued.provider,
    };
  }

  /** Production verification cannot be disabled by an accidental environment setting. */
  private isEmailVerifyRequired(): boolean {
    return process.env.NODE_ENV === 'production' || this.config.get<string>('REQUIRE_EMAIL_VERIFICATION') === 'true';
  }

  /** 验证邮箱：凭邮件中的 token 置位 emailVerifiedAt，验证通过后直接登录 */
  async verifyEmail(rawToken: string) {
    const tokenHash = createHash('sha256').update(rawToken).digest('hex');

    const record = await this.prisma.withEmailVerifyLookup((tx) =>
      tx.emailVerificationToken.findUnique({
        where: { tokenHash },
        include: { user: true },
      }),
    );

    if (!record || record.consumedAt) {
      throw new BadRequestException({
        code: 'TOKEN_INVALID',
        message: '验证链接无效或已使用，请重新获取',
      });
    }
    if (record.expiresAt < new Date()) {
      throw new BadRequestException({
        code: 'TOKEN_EXPIRED',
        message: '验证链接已过期，请重新获取',
      });
    }

    const user = await this.prisma.withUser(record.userId, async (tx) => {
      const consumed = await tx.emailVerificationToken.updateMany({
        where: { id: record.id, consumedAt: null, expiresAt: { gt: new Date() } },
        data: { consumedAt: new Date() },
      });
      if (consumed.count !== 1) throw new BadRequestException({ code: 'TOKEN_INVALID', message: '验证链接无效或已使用，请重新获取' });
      return tx.user.update({
        where: { id: record.userId },
        data: { emailVerifiedAt: new Date() },
      });
    });

    return this.issueToken(user);
  }

  /** 重发验证邮件（60 秒频率限制；不暴露邮箱是否存在） */
  async resendVerification(email: string) {
    email = email.trim().toLowerCase();
    await this.limitPublicAction('resend-email', email, 1, 60);
    const user = await this.prisma.user.findUnique({ where: { email } });
    if (!user || user.emailVerifiedAt) {
      return { ok: true };
    }

    const latest = await this.prisma.withUser(user.id, (tx) =>
      tx.emailVerificationToken.findFirst({
        where: { userId: user.id },
        orderBy: { createdAt: 'desc' },
      }),
    );

    if (latest && Date.now() - latest.createdAt.getTime() < 60_000) {
      throw new HttpException(
        {
          code: 'RESEND_RATE_LIMIT',
          message: '发送过于频繁，请 1 分钟后再试',
        },
        HttpStatus.TOO_MANY_REQUESTS,
      );
    }

    const issued = await this.issueVerification(user);
    return { ok: true, emailSent: issued.sent };
  }

  /** 生成验证凭证（sha256 哈希入库，原始值只出现在邮件链接中）并发信 */
  private async issueVerification(user: { id: string; email: string; name: string }) {
    const rawToken = nanoid(32);
    const tokenHash = createHash('sha256').update(rawToken).digest('hex');
    const expiresAt = new Date(Date.now() + 24 * 60 * 60 * 1000);

    await this.prisma.withUser(user.id, async (tx) => {
      await tx.$executeRaw`SELECT pg_advisory_xact_lock(hashtext(${`email-verification:${user.id}`}))`;
      const latest = await tx.emailVerificationToken.findFirst({ where: { userId: user.id }, orderBy: { createdAt: 'desc' } });
      if (latest && Date.now() - latest.createdAt.getTime() < 60_000) throw new HttpException('发送过于频繁，请 1 分钟后再试', HttpStatus.TOO_MANY_REQUESTS);
      return tx.emailVerificationToken.create({
        data: { userId: user.id, tokenHash, expiresAt },
      });
    });

    const webUrl = this.config.get<string>('WEB_URL') ?? 'http://localhost:3000';
    const url = `${webUrl}/verify-email?token=${rawToken}`;

    try {
      const res = await this.mail.sendVerificationEmail(user.email, url, user.name);
      return { sent: true, provider: res.provider };
    } catch (e) {
      this.logger.error(
        `验证邮件发送失败 userId=${user.id}: ${(e as Error).message}`,
      );
      return { sent: false, provider: 'none' as const };
    }
  }

  /**
   * 忘记密码：对注册邮箱发送重置链接（1 小时有效，60 秒频控）。
   * 不暴露邮箱是否注册：未命中统一返回 ok。
   */
  async requestPasswordReset(email: string) {
    const user = await this.prisma.user.findUnique({ where: { email } });
    if (!user) {
      return { ok: true };
    }

    const latest = await this.prisma.withUser(user.id, (tx) =>
      tx.passwordResetToken.findFirst({
        where: { userId: user.id },
        orderBy: { createdAt: 'desc' },
      }),
    );

    if (latest && Date.now() - latest.createdAt.getTime() < 60_000) {
      throw new HttpException(
        {
          code: 'RESEND_RATE_LIMIT',
          message: '发送过于频繁，请 1 分钟后再试',
        },
        HttpStatus.TOO_MANY_REQUESTS,
      );
    }

    const issued = await this.issuePasswordReset(user);
    return { ok: true, emailSent: issued.sent };
  }

  /** 重置密码：校验链接后写入新密码并直接登录 */
  async resetPassword(rawToken: string, newPassword: string) {
    const tokenHash = createHash('sha256').update(rawToken).digest('hex');

    const record = await this.prisma.withPasswordResetLookup((tx) =>
      tx.passwordResetToken.findUnique({
        where: { tokenHash },
        include: { user: true },
      }),
    );

    if (!record || record.consumedAt) {
      throw new BadRequestException({
        code: 'TOKEN_INVALID',
        message: '重置链接无效或已使用，请重新获取',
      });
    }
    if (record.expiresAt < new Date()) {
      throw new BadRequestException({
        code: 'TOKEN_EXPIRED',
        message: '重置链接已过期，请重新获取',
      });
    }
    if (record.user.status === 'DISABLED') {
      throw new ForbiddenException({
        code: 'ACCOUNT_DISABLED',
        message: '账号已停用，无法重置密码',
      });
    }

    const passwordHash = await bcrypt.hash(newPassword, 12);
    const user = await this.prisma.withUser(record.userId, async (tx) => {
      await tx.passwordResetToken.update({
        where: { id: record.id },
        data: { consumedAt: new Date() },
      });
      return tx.user.update({
        where: { id: record.userId },
        data: { passwordHash, tokenVersion: { increment: 1 } },
      });
    });

    return this.issueToken(user);
  }

  /** 生成密码重置凭证（sha256 哈希入库）并发信 */
  private async issuePasswordReset(user: { id: string; email: string; name: string }) {
    const rawToken = nanoid(32);
    const tokenHash = createHash('sha256').update(rawToken).digest('hex');
    const expiresAt = new Date(Date.now() + 60 * 60 * 1000);

    await this.prisma.withUser(user.id, (tx) =>
      tx.passwordResetToken.create({
        data: { userId: user.id, tokenHash, expiresAt },
      }),
    );

    const webUrl = this.config.get<string>('WEB_URL') ?? 'http://localhost:3000';
    const url = `${webUrl}/reset-password?token=${rawToken}`;

    try {
      const res = await this.mail.sendPasswordResetEmail(user.email, url, user.name);
      return { sent: true, provider: res.provider };
    } catch (e) {
      this.logger.error(
        `重置邮件发送失败 userId=${user.id}: ${(e as Error).message}`,
      );
      return { sent: false, provider: 'none' as const };
    }
  }

  /** 邮箱 + 密码登录 */
  async login(dto: LoginDto, _meta: RequestMeta) {
    dto.email = dto.email.trim().toLowerCase();
    const bucket = Math.floor(Date.now() / 900000);
    const key = createHash('sha256').update(`${dto.email.trim().toLowerCase()}:${_meta.ip}:${bucket}`).digest('hex');
    const rows = await this.prisma.$queryRaw<{ count: number }[]>`
      INSERT INTO auth_login_limit(key,count,expires_at) VALUES(${key},1,NOW()+INTERVAL '15 minutes')
      ON CONFLICT(key) DO UPDATE SET count=auth_login_limit.count+1 RETURNING count`;
    if (rows[0].count > 50) throw new HttpException('登录尝试过多，请稍后重试', HttpStatus.TOO_MANY_REQUESTS);
    await this.prisma.$executeRaw`DELETE FROM auth_login_limit WHERE expires_at<NOW()`;
    const user = await this.prisma.user.findUnique({ where: { email: dto.email } });
    if (!user || !user.passwordHash) {
      throw new UnauthorizedException({
        code: 'INVALID_CREDENTIALS',
        message: '邮箱或密码错误',
      });
    }
    const ok = await bcrypt.compare(dto.password, user.passwordHash);
    if (!ok) {
      throw new UnauthorizedException({
        code: 'INVALID_CREDENTIALS',
        message: '邮箱或密码错误',
      });
    }
    if (user.status === 'DISABLED') {
      throw new UnauthorizedException({ code: 'ACCOUNT_DISABLED', message: '账号已停用' });
    }
    if (!user.emailVerifiedAt && this.isEmailVerifyRequired()) {
      throw new ForbiddenException({
        code: 'EMAIL_NOT_VERIFIED',
        message: '邮箱尚未验证，请先查收验证邮件完成验证',
      });
    }

    return this.issueToken(user);
  }

  /** 发起 OAuth：返回授权 URL（state 存 Redis，5 分钟一次性消费） */
  async getOAuthUrl(provider: ProviderKey) {
    const url = await this.oauth.getAuthorizeUrl(provider);
    return { url };
  }

  getEnabledOAuthProviders() {
    return { google: this.oauth.isEnabled('google'), github: this.oauth.isEnabled('github'), email_signup: process.env.NODE_ENV !== 'production' || this.mail.isLive,
      password_min_length: process.env.NODE_ENV === 'production' ? 12 : 8, require_email_verification: this.isEmailVerifyRequired(), registration_trial_tokens: '100000' };
  }

  /** OAuth 回调：code 换资料，查找/创建用户；新用户开通个人组织 */
  async handleOAuthCallback(provider: ProviderKey, code: string, state: string) {
    const profile = await this.oauth.exchangeCode(provider, code, state);
    const providerEnum = provider === 'google' ? 'GOOGLE' : 'GITHUB';

    const user = await this.prisma.provision(async (tx) => {
      const existing = await tx.userOAuth.findUnique({
        where: { provider_providerUserId: { provider: providerEnum, providerUserId: profile.id } },
        include: { user: true },
      });
      if (existing) {
        await tx.userOAuth.update({
          where: { id: existing.id },
          data: { accessToken: profile.accessToken, refreshToken: profile.refreshToken },
        });
        return existing.user;
      }

      let u = profile.email
        ? await tx.user.findUnique({ where: { email: profile.email } })
        : null;

      if (!u) {
        u = await tx.user.create({
          data: {
            email: profile.email || `${profile.id}@${provider}.oauth`,
            passwordHash: null,
            name: profile.name || profile.email || 'OAuth User',
            avatarUrl: profile.avatarUrl,
            emailVerifiedAt: new Date(),
          },
        });

        const orgName = `${u.name} 的组织`;
        const org = await this.createOrgWithUniqueSlug(tx, orgName);
        await tx.$executeRaw`SELECT set_config('app.current_org_id', ${org.id}, true)`;
        const roleMap = await this.provisioning.cloneTemplateRoles(tx, org.id);
        const membership = await tx.membership.create({
          data: { organizationId: org.id, userId: u.id, status: 'ACTIVE' },
        });
        await tx.membershipRole.create({
          data: { membershipId: membership.id, roleId: roleMap.get('OWNER')! },
        });
      }

      await tx.userOAuth.create({
        data: {
          userId: u.id,
          provider: providerEnum,
          providerUserId: profile.id,
          accessToken: profile.accessToken,
          refreshToken: profile.refreshToken,
        },
      });
      return u;
    });

    return this.issueToken(user);
  }

  issueToken(user: { id: string; email: string; name: string; tokenVersion?: number }) {
    const payload = { sub: user.id, email: user.email, name: user.name, version: user.tokenVersion ?? 0 };
    const accessToken = this.jwt.sign(payload, {
      secret: this.config.get('JWT_SECRET'),
      expiresIn: this.config.get('JWT_ACCESS_EXPIRES_IN', '1h'),
    });
    return {
      accessToken,
      tokenType: 'Bearer',
      user: { id: user.id, email: user.email, name: user.name },
    };
  }

  async logout(userId: string) {
    await this.prisma.user.update({ where: { id: userId }, data: { tokenVersion: { increment: 1 } } });
    return { success: true };
  }

  private slugify(s: string): string {
    return (
      s
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/(^-|-$)/g, '')
        .slice(0, 40) || 'org'
    );
  }

  /** Random suffix avoids same-name races; a unique conflict is handled after rollback. */
  private async createOrgWithUniqueSlug(tx: Prisma.TransactionClient, name: string) {
    const slug = `${this.slugify(name)}-${nanoid(12).toLowerCase()}`;
    return tx.organization.create({ data: { name, slug, monthlyTokenQuota: 100000n } });
  }

  private async limitPublicAction(action: string, identity: string, limit: number, seconds: number) {
    const bucket = Math.floor(Date.now() / (seconds * 1000));
    const key = createHash('sha256').update(`${action}:${identity}:${bucket}`).digest('hex');
    const rows = await this.prisma.$queryRaw<{ count: number }[]>`
      INSERT INTO auth_login_limit(key,count,expires_at) VALUES(${key},1,NOW()+${seconds}*INTERVAL '1 second')
      ON CONFLICT(key) DO UPDATE SET count=auth_login_limit.count+1 RETURNING count`;
    if (rows[0].count > limit) throw new HttpException({ code: 'AUTH_RATE_LIMIT', message: '请求过于频繁，请稍后再试' }, HttpStatus.TOO_MANY_REQUESTS);
  }
}

export interface RequestMeta {
  traceId: string;
  ip: string;
}
