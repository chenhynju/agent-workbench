import {
  OnGatewayConnection,
  OnGatewayDisconnect,
  OnGatewayInit,
  WebSocketGateway,
  WebSocketServer,
  ConnectedSocket,
  MessageBody,
  SubscribeMessage,
} from '@nestjs/websockets';
import { Logger } from '@nestjs/common';
import { JwtService } from '@nestjs/jwt';
import { ConfigService } from '@nestjs/config';
import { Server, Socket } from 'socket.io';
import { PrismaService } from '../../prisma/prisma.service';
import { RealtimeEventsService } from './realtime-events.service';

interface PresenceUser {
  userId: string;
  name: string;
  color: string;
}

interface SocketData {
  user: { id: string; name: string; email: string };
  joinedOrgs: string[];
}

type OrgSocket = Socket<any, any, any, SocketData>;

function colorFor(userId: string): string {
  let h = 0;
  for (let i = 0; i < userId.length; i++) h = (h * 31 + userId.charCodeAt(i)) % 360;
  return `hsl(${h}, 65%, 45%)`;
}

/**
 * 组织实时网关。
 * 房间 = 租户边界：org:{orgId}（组织级广播：新交易/合约事件/presence）。
 * 安全：握手必须携带有效 JWT；org:join 前服务端反查 ACTIVE membership；
 * 每 30 秒复校成员状态，停用/移除即强制离开房间。
 */
@WebSocketGateway({
  cors: { origin: true, credentials: true },
})
export class CollaborationGateway
  implements OnGatewayInit, OnGatewayConnection, OnGatewayDisconnect
{
  @WebSocketServer()
  server!: Server;

  private readonly logger = new Logger(CollaborationGateway.name);
  private readonly jwt: JwtService;

  constructor(
    private readonly prisma: PrismaService,
    private readonly config: ConfigService,
    private readonly events: RealtimeEventsService,
  ) {
    this.jwt = new JwtService({
      secret: config.get<string>('JWT_SECRET') ?? 'dev-secret',
    });
  }

  afterInit() {
    this.events.bindServer(this.server);
    setInterval(() => this.revalidateSockets().catch(() => undefined), 30_000);
  }

  /* ---------------- 连接 / 断开 ---------------- */

  /**
   * 鉴权并初始化 client.data。幂等：handleConnection 与消息处理器都可能调用。
   * 不把鉴权只放在 handleConnection：后者是异步的，客户端可能在其完成前
   * 就发出 org:join，因此消息处理器必须能独立完成鉴权。
   */
  private async authenticate(client: OrgSocket) {
    if (client.data.user) return client.data.user;
    const raw =
      (client.handshake.auth?.token as string | undefined) ??
      (client.handshake.query?.token as string | undefined);
    if (!raw) return null;

    let userId = '';
    try {
      const payload = await this.jwt.verifyAsync(raw);
      userId = payload.sub as string;
    } catch {
      return null;
    }

    const user = await this.prisma.withUser(userId, (tx) =>
      tx.user.findFirst({
        where: { id: userId, status: 'NORMAL' },
        select: { id: true, name: true, email: true },
      }),
    );
    if (!user) return null;

    client.data.user = { id: user.id, name: user.name, email: user.email };
    if (!client.data.joinedOrgs) client.data.joinedOrgs = [];
    return client.data.user;
  }

  async handleConnection(client: OrgSocket) {
    const user = await this.authenticate(client);
    if (!user) {
      client.disconnect(true);
      return;
    }
    // 个人房间：服务端可向指定用户推送（如交易状态变更通知）
    client.join(RealtimeEventsService.userRoom(user.id));
  }

  async handleDisconnect(client: OrgSocket) {
    if (!client.data.user) return;
    const orgs = [...(client.data.joinedOrgs ?? [])];
    client.data.joinedOrgs = [];
    for (const orgId of orgs) {
      client.leave(RealtimeEventsService.orgRoom(orgId));
      await this.broadcastPresence(orgId);
    }
  }

  /* ---------------- 房间管理 ---------------- */

  @SubscribeMessage('org:join')
  async joinOrg(
    @ConnectedSocket() client: OrgSocket,
    @MessageBody() body: { organizationId: string },
  ) {
    // 消息可能先于 handleConnection 的异步鉴权到达：就地补做鉴权
    const user = await this.authenticate(client);
    if (!user) {
      client.disconnect(true);
      return { ok: false, code: 'UNAUTHORIZED' };
    }
    if (!body?.organizationId) return { ok: false };

    const allowed = await this.prisma.withUser(user.id, (tx) =>
      tx.membership.findFirst({
        where: { organizationId: body.organizationId, status: 'ACTIVE' },
      }),
    );
    if (!allowed) return { ok: false, code: 'NOT_MEMBER' };

    if (!client.data.joinedOrgs.includes(body.organizationId)) {
      client.data.joinedOrgs.push(body.organizationId);
    }
    client.join(RealtimeEventsService.orgRoom(body.organizationId));

    await this.broadcastPresence(body.organizationId);
    return { ok: true };
  }

  @SubscribeMessage('org:leave')
  async leaveOrg(
    @ConnectedSocket() client: OrgSocket,
    @MessageBody() body: { organizationId: string },
  ) {
    client.leave(RealtimeEventsService.orgRoom(body.organizationId));
    client.data.joinedOrgs = (client.data.joinedOrgs ?? []).filter((id) => id !== body.organizationId);
    await this.broadcastPresence(body.organizationId);
    return { ok: true };
  }

  @SubscribeMessage('presence:request')
  async requestPresence(
    @ConnectedSocket() client: OrgSocket,
    @MessageBody() body: { organizationId: string },
  ) {
    if (body?.organizationId) await this.broadcastPresence(body.organizationId);
    return { ok: true };
  }

  /* ---------------- 内部方法 ---------------- */

  /** 向组织房间推送当前在线成员列表（跨节点聚合） */
  private async broadcastPresence(organizationId: string) {
    const room = RealtimeEventsService.orgRoom(organizationId);
    const sockets = await this.server.in(room).fetchSockets();
    const users = new Map<string, PresenceUser>();
    for (const s of sockets) {
      const u = (s.data as SocketData).user;
      if (u) users.set(u.id, { userId: u.id, name: u.name, color: colorFor(u.id) });
    }
    this.server.to(room).emit('presence:update', { organizationId, users: [...users.values()] });
  }

  /** 周期性复校：成员关系失效则强制离开房间并通知房间其余成员 */
  private async revalidateSockets() {
    const sockets = await this.server.fetchSockets();
    for (const s of sockets as unknown as OrgSocket[]) {
      const data = s.data as SocketData;
      if (!data.user) continue;
      for (const orgId of data.joinedOrgs) {
        const ms = await this.prisma.withUser(data.user.id, (tx) =>
          tx.membership.findFirst({
            where: { organizationId: orgId, status: 'ACTIVE' },
          }),
        );
        if (!ms) {
          s.leave(RealtimeEventsService.orgRoom(orgId));
          data.joinedOrgs = data.joinedOrgs.filter((id) => id !== orgId);
          s.emit('membership:revoked', { organizationId: orgId });
          await this.broadcastPresence(orgId);
        }
      }
    }
  }
}
