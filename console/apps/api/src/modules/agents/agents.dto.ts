import { Type } from 'class-transformer';
import { ArrayMaxSize, ArrayMinSize, IsArray, IsBoolean, IsOptional, IsString, Matches, MaxLength, MinLength, ValidateNested } from 'class-validator';

export class AgentEvidenceDto {
  @IsString() @Matches(/^E[1-9][0-9]*$/) id!: string;
  @IsString() @MinLength(1) @MaxLength(200) title!: string;
  @IsString() @MinLength(1) @MaxLength(12000) text!: string;
  @IsOptional() @IsString() @MaxLength(1000) url?: string;
}

export class CreateAgentRunDto {
  @IsOptional() @IsBoolean() web_search?: boolean;
  @IsOptional() @IsString() @Matches(/^(default|deepseek|qwen|chatglm|custom)$/) provider?: string;
  @IsString() @MinLength(3) @MaxLength(500) topic!: string;
  @IsArray() @ArrayMinSize(0) @ArrayMaxSize(12)
  @ValidateNested({ each: true }) @Type(() => AgentEvidenceDto)
  evidence!: AgentEvidenceDto[];
}

export class AgentDecisionDto {
  @IsBoolean() approved!: boolean;
  @IsString() @Matches(/^[a-f0-9]{64}$/) report_hash!: string;
}
