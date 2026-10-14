import { IsString, MinLength, MaxLength } from 'class-validator';

export class CreateSessionDto {
  @IsString()
  modelId!: string;
}

export class SendMessageDto {
  @IsString()
  @MinLength(1)
  @MaxLength(64000)
  content!: string;
}

export class RenameSessionDto {
  @IsString()
  @MinLength(1)
  @MaxLength(60)
  title!: string;
}
