import { Module } from '@nestjs/common';
import { AgentsModule } from '../agents/agents.module';
import { DatasetsController } from './datasets.controller';

@Module({ imports: [AgentsModule], controllers: [DatasetsController] })
export class DatasetsModule {}
