import { Body, Controller, Get, Post, Query, Req, Res, UseGuards } from '@nestjs/common';
import { Request, Response } from 'express';
import { ConfigService } from '@nestjs/config';
import { Public } from '../../common/decorators/public.decorator';
import { CurrentOrg, OrgContext } from '../../common/decorators/current-org.decorator';
import { CurrentUser } from '../../common/decorators/current-user.decorator';
import { RequirePermissions } from '../../common/decorators/permissions.decorator';
import { OrgContextGuard } from '../../common/guards/org-context.guard';
import { PermissionsGuard } from '../../common/guards/permissions.guard';
import { CalendarService } from './calendar.service';

@Controller('calendar')
export class CalendarController {
  constructor(private readonly calendar:CalendarService,private readonly config:ConfigService){}
  @Get('status') @UseGuards(OrgContextGuard,PermissionsGuard) @RequirePermissions('agent:read')
  status(@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){return this.calendar.status(org.organizationId,me.id);}
  @Post('google/authorize') @UseGuards(OrgContextGuard,PermissionsGuard) @RequirePermissions('agent:create')
  authorize(@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string},@Res({passthrough:true}) res:Response){const value=this.calendar.authorize(org.organizationId,me.id);res.cookie('calendar_oauth',value.browser,{httpOnly:true,secure:process.env.NODE_ENV==='production',sameSite:'lax',maxAge:600000,path:'/api/v1/calendar/google/callback'});return {url:value.url};}
  @Public() @Get('google/callback')
  async callback(@Query('code') code:string,@Query('state') state:string,@Req() req:Request,@Res() res:Response){let result='connected';try{await this.calendar.callback(code,state,req.cookies?.calendar_oauth||'');}catch{result='failed';}res.clearCookie('calendar_oauth',{path:'/api/v1/calendar/google/callback'});res.redirect(`${this.config.get<string>('WEB_URL','http://127.0.0.1:3100')}/calendar?connection=${result}`);}
  @Get('events') @UseGuards(OrgContextGuard,PermissionsGuard) @RequirePermissions('agent:read')
  events(@Query('start') start:string,@Query('end') end:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){return this.calendar.events(org.organizationId,me.id,start,end);}
  @Get('freebusy') @UseGuards(OrgContextGuard,PermissionsGuard) @RequirePermissions('agent:read')
  freebusy(@Query('start') start:string,@Query('end') end:string,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){return this.calendar.freebusy(org.organizationId,me.id,start,end);}
  @Post('events') @UseGuards(OrgContextGuard,PermissionsGuard) @RequirePermissions('agent:create')
  create(@Body() body:unknown,@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){return this.calendar.create(org.organizationId,me.id,body);}
  @Post('reconcile') @UseGuards(OrgContextGuard,PermissionsGuard) @RequirePermissions('agent:create')
  reconcile(@Body() body:{id:string},@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){return this.calendar.reconcile(org.organizationId,me.id,body.id);}
  @Post('disconnect') @UseGuards(OrgContextGuard,PermissionsGuard) @RequirePermissions('agent:create')
  disconnect(@CurrentOrg() org:OrgContext,@CurrentUser() me:{id:string}){return this.calendar.disconnect(org.organizationId,me.id);}
}
