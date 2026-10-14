import { Injectable, NotFoundException } from '@nestjs/common';
import { createHash, randomBytes } from 'node:crypto';
import { PrismaService, TxClient } from '../../prisma/prisma.service';

const KEY_PREFIX = 'sk-llm-';

/** 对外响应字段：keyHash 只存不返 */
const PUBLIC_KEY_SELECT = {
  id: true,
  organizationId: true,
  name: true,
  keyPrefix: true,
  status: true,
  lastUsedAt: true,
  expiresAt: true,
  createdById: true,
  createdAt: true,
  revokedAt: true,
} as const;

export interface GeneratedKey {
  /** 完整明文 Key，仅创建时返回一次 */
  plaintextKey: string;
  keyPrefix: string;
  keyHash: string;
}

@Injectable()
export class ApiKeysService {
  constructor(private readonly prisma: PrismaService) {}

  /** 生成新 Key：明文 = sk-llm- + 32 字节 url-safe 随机串；库存 sha256 哈希 */
  generate(): GeneratedKey {
    const secret = randomBytes(32).toString('base64url');
    const plaintextKey = `${KEY_PREFIX}${secret}`;
    const keyHash = createHash('sha256').update(plaintextKey).digest('hex');
    return { plaintextKey, keyPrefix: plaintextKey.slice(0, 16) + '…', keyHash };
  }

  /** 供外部网关鉴权调用：按明文取哈希查有效 Key */
  async verify(plaintextKey: string) {
    const keyHash = createHash('sha256').update(plaintextKey).digest('hex');
    const key = await this.prisma.withApiKeyLookup(keyHash, (tx) => tx.apiKey.findFirst({
      where: {
        keyHash,
        status: 'ACTIVE',
        OR: [{ expiresAt: null }, { expiresAt: { gt: new Date() } }],
      },
      select: PUBLIC_KEY_SELECT,
    }));
    if (!key) return null;
    return this.prisma.withOrg(key.organizationId, async (tx) => {
      const org = await tx.organization.findFirst({ where: { id: key.organizationId, status: 'ACTIVE' } });
      if (!org) return null;
      return tx.apiKey.findFirst({
        where: {
          id: key.id, organizationId: key.organizationId, status: 'ACTIVE',
          OR: [{ expiresAt: null }, { expiresAt: { gt: new Date() } }],
        },
        select: PUBLIC_KEY_SELECT,
      });
    });
  }

  async list(organizationId: string) {
    return this.prisma.withOrg(organizationId, (tx) =>
      tx.apiKey.findMany({
        where: { organizationId },
        orderBy: { createdAt: 'desc' },
        select: PUBLIC_KEY_SELECT,
      }),
    );
  }

  async create(
    organizationId: string,
    userId: string,
    name: string,
    expiresAt?: string,
    tx?: TxClient,
  ): Promise<{ id: string; plaintextKey: string }> {
    const { plaintextKey, keyPrefix, keyHash } = this.generate();
    const write = (client: TxClient) => client.apiKey.create({
      data: {
        organizationId,
        name,
        keyPrefix,
        keyHash,
        expiresAt: expiresAt ? new Date(expiresAt) : null,
        createdById: userId,
      },
    });
    const key = await (tx ? write(tx) : this.prisma.withOrg(organizationId, write));
    return { id: key.id, plaintextKey };
  }

  async rename(organizationId: string, id: string, name: string, tx?: TxClient) {
    const write = async (tx: TxClient) => {
      const existing = await tx.apiKey.findFirst({ where: { id, organizationId } });
      if (!existing) throw new NotFoundException({ code: 'NOT_FOUND', message: 'API Key 不存在' });
      return tx.apiKey.update({ where: { id }, data: { name }, select: PUBLIC_KEY_SELECT });
    };
    return tx ? write(tx) : this.prisma.withOrg(organizationId, write);
  }

  async revoke(organizationId: string, id: string, tx?: TxClient) {
    const write = async (tx: TxClient) => {
      const existing = await tx.apiKey.findFirst({ where: { id, organizationId } });
      if (!existing) throw new NotFoundException({ code: 'NOT_FOUND', message: 'API Key 不存在' });
      if (existing.status === 'REVOKED') {
        return tx.apiKey.findFirstOrThrow({ where: { id }, select: PUBLIC_KEY_SELECT });
      }
      return tx.apiKey.update({
        where: { id },
        data: { status: 'REVOKED', revokedAt: new Date() },
        select: PUBLIC_KEY_SELECT,
      });
    };
    return tx ? write(tx) : this.prisma.withOrg(organizationId, write);
  }
}
