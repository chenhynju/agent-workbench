import { IsEmail, IsString, MinLength, MaxLength, IsOptional } from 'class-validator';
import { Transform } from 'class-transformer';

export class RegisterDto {
  @IsEmail()
  @MaxLength(254)
  @Transform(({ value }) => typeof value === 'string' ? value.trim().toLowerCase() : value)
  email: string;

  @IsString()
  @MinLength(8)
  @MaxLength(72)
  password: string;

  @IsString()
  @MinLength(1)
  @MaxLength(64)
  @Transform(({ value }) => typeof value === 'string' ? value.trim() : value)
  name: string;

  @IsOptional()
  @IsString()
  @MaxLength(64)
  @Transform(({ value }) => typeof value === 'string' ? value.trim() : value)
  organizationName?: string;
}
