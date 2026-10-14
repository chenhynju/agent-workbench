import { NestFactory } from '@nestjs/core';
import { NestExpressApplication } from '@nestjs/platform-express';
import { ValidationPipe, Logger } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { DocumentBuilder, SwaggerModule } from '@nestjs/swagger';
import helmet from 'helmet';
import cookieParser from 'cookie-parser';
import { AppModule } from './app.module';
import { HttpExceptionFilter } from './common/filters/http-exception.filter';
import { RedisIoAdapter } from './modules/realtime/redis-io.adapter';
import { StructuredLogger } from './common/services/structured-logger.service';

// BigInt（月度 Token 配额）默认无法 JSON.stringify，统一序列化为十进制字符串
(BigInt.prototype as unknown as { toJSON: () => string }).toJSON = function () {
  return this.toString();
};

async function bootstrap() {
  const isProd = process.env.NODE_ENV === 'production';
  const app = await NestFactory.create<NestExpressApplication>(AppModule, {
    // 生产输出结构化 JSON 日志，便于 CloudWatch/ELK 解析；开发保留可读日志
    logger: isProd ? new StructuredLogger() : ['error', 'warn', 'log'],
  });

  const config = app.get(ConfigService);
  app.useBodyParser('json', { limit: '1mb' });
  const port = config.get<number>('APP_PORT', 3001);

  const requestLogger = new Logger('HttpRequest');
  app.use((req: any, res: any, next: any) => {
    const started = Date.now();
    res.on('finish', () => requestLogger.log({ event: 'http_request', trace_id: req.traceId,
      tenant: req.orgContext?.organizationId, actor: req.user?.id, route: req.route?.path || 'unmatched',
      status_code: res.statusCode, duration_ms: Date.now() - started }));
    next();
  });
  app.use(helmet());
  app.use(cookieParser());
  if (isProd && ((config.get<string>('JWT_SECRET') || '').length < 32 || !config.get<string>('WEB_URL', '').startsWith('https://'))) {
    throw new Error('Production requires a strong JWT_SECRET and HTTPS WEB_URL');
  }
  const origins = new Set(config.get<string>('WEB_URL', 'http://127.0.0.1:3100').split(','));
  app.use((req: any, res: any, next: any) => {
    if (!['GET', 'HEAD', 'OPTIONS'].includes(req.method) && req.cookies?.access_token && !req.headers.authorization && !origins.has(req.headers.origin)) {
      return res.status(403).json({ message: '请求来源校验失败' });
    }
    next();
  });
  app.enableCors({
    origin: config.get('WEB_URL', 'http://localhost:3000').split(','),
    credentials: true,
  });

  app.useGlobalPipes(
    new ValidationPipe({
      whitelist: true,
      transform: true,
      forbidNonWhitelisted: true,
    }),
  );

  app.useGlobalFilters(new HttpExceptionFilter());

  // Swagger
  if (!isProd) {
  const swaggerConfig = new DocumentBuilder()
    .setTitle('LLM Console API')
    .setDescription('大模型应用外围 Web 系统 - 身份/RBAC + API Key/模型目录/Playground/用量配额')
    .setVersion('0.1.0')
    .addBearerAuth()
    .build();
  const document = SwaggerModule.createDocument(app, swaggerConfig);
  SwaggerModule.setup('api/docs', app, document);
  }

  app.setGlobalPrefix('api/v1');

  // WebSocket 走 Redis adapter，多节点部署时房间广播/presence 跨节点一致
  const redisUrl = config.get<string>('REDIS_URL');
  if (redisUrl) {
    const redisAdapter = new RedisIoAdapter(app);
    try {
      await redisAdapter.connectToRedis(redisUrl);
      app.useWebSocketAdapter(redisAdapter);
    } catch (e) {
      if (isProd) throw e;
      Logger.warn(`Redis 不可用，WebSocket 降级为单机模式：${(e as Error).message}`, 'Bootstrap');
    }
  }

  await app.listen(port, config.get<string>('APP_HOST', '127.0.0.1'));
  Logger.log(`LLM Console API running on http://localhost:${port}/api/v1`, 'Bootstrap');
  Logger.log(`Swagger docs at http://localhost:${port}/api/docs`, 'Bootstrap');
}
bootstrap();
