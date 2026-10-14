import { Injectable, LoggerService, LogLevel } from '@nestjs/common';
import { AsyncLocalStorage } from 'async_hooks';

/** 请求级上下文存储，让日志自动携带 traceId（不依赖静态变量，避免并发串扰） */
export const requestContext = new AsyncLocalStorage<{ traceId?: string }>();

/**
 * 结构化 JSON 日志：每行一个 JSON 对象，便于 CloudWatch / ELK / Loki 解析与告警。
 * 字段：ts、level、context、msg、traceId（请求内自动注入）。
 */
@Injectable()
export class StructuredLogger implements LoggerService {
  private emit(level: LogLevel, message: any, context?: string, trace?: string) {
    const ctx = requestContext.getStore();
    const entry: Record<string, unknown> = {
      ts: new Date().toISOString(),
      level,
      msg: typeof message === 'string' ? message : safeStringify(message),
    };
    if (message && typeof message === 'object' && message.event === 'http_request') {
      for (const key of ['event', 'trace_id', 'tenant', 'actor', 'route', 'status_code', 'duration_ms']) entry[key] = message[key];
      entry.msg = 'HTTP request';
    }
    if (typeof entry.msg === 'string') {
      for (const [key, value] of Object.entries(process.env)) {
        if (value && value.length >= 8 && /KEY|SECRET|TOKEN|PASSWORD|DATABASE.*URL|REDIS_URL/.test(key)) entry.msg = (entry.msg as string).split(value).join('[REDACTED]');
      }
      entry.msg = (entry.msg as string).replace(/(?:sk-|tvly-)[A-Za-z0-9_-]{8,}/gi, '[REDACTED]');
    }
    if (context) entry.context = context;
    if (ctx?.traceId) entry.traceId = ctx.traceId;
    if (trace) {
      let safeTrace = trace;
      for (const [key, value] of Object.entries(process.env)) {
        if (value && value.length >= 8 && /KEY|SECRET|TOKEN|PASSWORD|DATABASE.*URL|REDIS_URL/.test(key)) safeTrace = safeTrace.split(value).join('[REDACTED]');
      }
      entry.trace = safeTrace.replace(/(?:sk-|tvly-)[A-Za-z0-9_-]{8,}/gi, '[REDACTED]').replace(/Bearer\s+[A-Za-z0-9._-]+/gi, 'Bearer [REDACTED]');
    }
    const stream = level === 'error' || level === 'fatal' ? process.stderr : process.stdout;
    stream.write(JSON.stringify(entry) + '\n');
  }

  log(message: any, context?: string) {
    this.emit('log', message, context);
  }
  error(message: any, trace?: string, context?: string) {
    this.emit('error', message, context, trace);
  }
  warn(message: any, context?: string) {
    this.emit('warn', message, context);
  }
  debug?(message: any, context?: string) {
    this.emit('debug', message, context);
  }
  verbose?(message: any, context?: string) {
    this.emit('verbose', message, context);
  }
  fatal?(message: any, traceOrContext?: string, context?: string) {
    this.emit('fatal', message, context, traceOrContext);
  }
}

function safeStringify(obj: any): string {
  try {
    return JSON.stringify(obj);
  } catch {
    return String(obj);
  }
}
