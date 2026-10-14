import { IsOptional, IsString, MaxLength, IsISO8601 } from 'class-validator';

export class CreateApiKeyDto {
  @IsString()
  @MaxLength(60)
  name!: string;

  @IsOptional()
  @IsISO8601()
  expiresAt?: string;
}

export class UpdateApiKeyDto {
  @IsString()
  @MaxLength(60)
  name!: string;
}
