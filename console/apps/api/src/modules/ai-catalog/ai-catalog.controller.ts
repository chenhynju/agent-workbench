import { Controller, Get, NotFoundException, Param } from '@nestjs/common';
import { PrismaService } from '../../prisma/prisma.service';

/**
 * 供应商 / 模型字典（平台级全局数据，不做组织隔离）。
 * Playground 模型选择与单价展示均从此接口读取。
 */
@Controller()
export class AiCatalogController {
  constructor(private readonly prisma: PrismaService) {}

  /** 全部启用供应商（含启用模型），管理端 Key 配置不经过这里 */
  @Get('providers')
  async providers() {
    const providers=await this.prisma.aiProvider.findMany({
      where: { status: 'NORMAL' },
      orderBy: { sort: 'asc' },
      include: {
        models: {
          where: { status: 'NORMAL' },
          orderBy: [{ sort: 'asc' }, { name: 'asc' }],
        },
      },
    });
    return providers.map(provider=>({...provider,configured:!!process.env[provider.envKey]}));
  }

  /** 全部启用模型（扁平，带供应商信息） */
  @Get('models')
  async models() {
    const models = await this.prisma.aiModel.findMany({
      where: { status: 'NORMAL', provider: { status: 'NORMAL' } },
      orderBy: [{ sort: 'asc' }, { name: 'asc' }],
      include: { provider: { select: { slug: true, name: true, envKey: true } } },
    });
    return models.filter(model => !!process.env[model.provider.envKey]?.trim()).map(model => ({
      ...model, provider: { slug: model.provider.slug, name: model.provider.name },
    }));
  }

  @Get('models/:id')
  async model(@Param('id') id: string) {
    const model = await this.prisma.aiModel.findUnique({
      where: { id },
      include: { provider: true },
    });
    if (!model || model.status === 'DISABLED') {
      throw new NotFoundException({ code: 'MODEL_NOT_FOUND', message: '模型不存在或已下线' });
    }
    return model;
  }
}
