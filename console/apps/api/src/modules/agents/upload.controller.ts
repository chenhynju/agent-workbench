import { BadRequestException, CanActivate, Controller, ExecutionContext, Get, Injectable, Post, Query, Req, Res, UploadedFile, UseGuards, UseInterceptors } from '@nestjs/common';
import { FileInterceptor } from '@nestjs/platform-express';
import { Request, Response } from 'express';
import { Public } from '../../common/decorators/public.decorator';
import { AgentsService } from './agents.service';

@Injectable()
export class UploadTicketGuard implements CanActivate {
  constructor(private readonly agents:AgentsService){}
  canActivate(context:ExecutionContext){const req=context.switchToHttp().getRequest<Request>();this.agents.verifyUploadTicket(String(req.headers['x-upload-ticket']||''));return true;}
}

@Controller('workbench')
export class DirectUploadController {
 constructor(private readonly agents:AgentsService){}
 @Public() @Post('direct-upload') @UseGuards(UploadTicketGuard)
 @UseInterceptors(FileInterceptor('file',{limits:{fileSize:10_000_000,files:1,fields:0}}))
 upload(@Req() req:Request,@UploadedFile() file:{buffer:Buffer}){if(!file)throw new BadRequestException('请选择文件');return this.agents.uploadWithTicket(String(req.headers['x-upload-ticket']||''),file.buffer);}
 @Public() @Get('direct-download')
 async download(@Query('ticket') ticket:string,@Res() res:Response){const data=await this.agents.downloadWithTicket(ticket);res.setHeader('Content-Type',data.mime||'application/octet-stream');res.setHeader('Content-Disposition',`attachment; filename*=UTF-8''${encodeURIComponent(data.name)}`);res.setHeader('Cache-Control','private, no-store');res.send(Buffer.from(data.content,'base64'));}
}
