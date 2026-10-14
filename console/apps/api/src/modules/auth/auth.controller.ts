import { Controller, Post, Body, Get, Query, Res, Req, Param } from '@nestjs/common';
import { Request, Response } from 'express';
import { AuthService } from './auth.service';
import { RegisterDto } from './dto/register.dto';
import { LoginDto } from './dto/login.dto';
import { VerifyEmailDto } from './dto/verify-email.dto';
import { ResendVerificationDto } from './dto/resend-verification.dto';
import { ForgotPasswordDto, ResetPasswordDto } from './dto/password-reset.dto';
import { CurrentUser } from '../../common/decorators/current-user.decorator';
import { Public } from '../../common/decorators/public.decorator';

@Controller('auth')
export class AuthController {
  constructor(private readonly auth: AuthService) {}

  private session(result: any, res: Response) {
    if (result.accessToken) res.cookie('access_token', result.accessToken, {
      httpOnly: true, secure: process.env.NODE_ENV === 'production', sameSite: 'strict',
      path: '/', maxAge: 3600000,
    });
    return result;
  }

  @Post('logout')
  async logout(@CurrentUser() user: { id: string }, @Res({ passthrough: true }) res: Response) {
    const result = await this.auth.logout(user.id);
    res.clearCookie('access_token', { path: '/', httpOnly: true, sameSite: 'strict', secure: process.env.NODE_ENV === 'production' });
    return result;
  }

  @Public()
  @Post('register')
  async register(@Body() dto: RegisterDto, @Req() req: Request, @Res({ passthrough: true }) res: Response) {
    return this.session(await this.auth.register(dto, { traceId: req.traceId, ip: req.ip || '' }), res);
  }

  @Public()
  @Post('verify-email')
  async verifyEmail(@Body() dto: VerifyEmailDto, @Res({ passthrough: true }) res: Response) {
    return this.session(await this.auth.verifyEmail(dto.token), res);
  }

  @Public()
  @Post('resend-verification')
  resendVerification(@Body() dto: ResendVerificationDto) {
    return this.auth.resendVerification(dto.email);
  }

  @Public()
  @Post('login')
  async login(@Body() dto: LoginDto, @Req() req: Request, @Res({ passthrough: true }) res: Response) {
    return this.session(await this.auth.login(dto, { traceId: req.traceId, ip: req.ip || '' }), res);
  }

  @Public()
  @Post('forgot-password')
  forgotPassword(@Body() dto: ForgotPasswordDto) {
    return this.auth.requestPasswordReset(dto.email);
  }

  @Public()
  @Post('reset-password')
  async resetPassword(@Body() dto: ResetPasswordDto, @Res({ passthrough: true }) res: Response) {
    return this.session(await this.auth.resetPassword(dto.token, dto.password), res);
  }

  @Public()
  @Get('oauth/providers')
  oauthProviders() {
    return this.auth.getEnabledOAuthProviders();
  }

  @Public()
  @Get('oauth/:provider/url')
  oauthUrl(@Param('provider') provider: 'google' | 'github') {
    return this.auth.getOAuthUrl(provider);
  }

  @Public()
  @Get('oauth/:provider/callback')
  oauthCallback(
    @Param('provider') provider: 'google' | 'github',
    @Query('code') code: string,
    @Query('state') state: string,
    @Res({ passthrough: true }) res: Response,
  ) {
    return this.auth
      .handleOAuthCallback(provider, code, state)
      .then((result) => {
        const webUrl = process.env.WEB_URL || 'http://localhost:3010';
        this.session(result, res);
        res.redirect(`${webUrl}/oauth/callback?session=cookie`);
      });
  }
}
