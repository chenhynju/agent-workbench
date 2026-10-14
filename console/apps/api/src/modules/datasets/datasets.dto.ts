import { Type } from 'class-transformer';
import { IsInt, IsObject, IsOptional, IsUUID, Max, Min } from 'class-validator';

export class DatasetQueryDto {
  @IsOptional() @Type(() => Number) @IsInt() @Min(1) @Max(50)
  limit?: number;

  @IsOptional() @IsUUID()
  cursor?: string;

  @IsOptional() @IsUUID()
  run_id?: string;
}

export class GovernanceDto {
  @IsInt() @Min(0)
  expected_revision!: number;

  // The execution service owns and strictly validates the complete dictionary schema.
  @IsObject()
  dictionary!: Record<string, unknown>;
}

export class RetentionDto {
  @IsInt() @Min(0)
  expected_revision!: number;

  @IsObject()
  policy!: Record<string, unknown>;
}
