import { Module } from '@nestjs/common';
import { AiCatalogController } from './ai-catalog.controller';

@Module({
  controllers: [AiCatalogController],
})
export class AiCatalogModule {}
