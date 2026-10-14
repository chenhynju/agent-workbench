import { Module } from '@nestjs/common';
import { AgentsModule } from '../agents/agents.module';
import { ExperimentsController } from './experiments.controller';
@Module({imports:[AgentsModule],controllers:[ExperimentsController]})
export class ExperimentsModule {}
