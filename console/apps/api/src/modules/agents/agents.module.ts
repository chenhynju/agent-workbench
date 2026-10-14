import { Module } from '@nestjs/common';
import { AgentsController } from './agents.controller';
import { AgentsService } from './agents.service';
import { WorkbenchController } from './workbench.controller';
import { DirectUploadController, UploadTicketGuard } from './upload.controller';
import { DataPlansController } from './data-plans.controller';

@Module({ controllers: [AgentsController, WorkbenchController, DirectUploadController, DataPlansController], providers: [AgentsService, UploadTicketGuard], exports: [AgentsService] })
export class AgentsModule {}
