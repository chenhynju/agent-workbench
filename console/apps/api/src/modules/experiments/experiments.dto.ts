import { IsIn, IsInt, IsObject, IsString, IsUUID, Length, Matches, Min } from 'class-validator';
export class ExperimentProposalDto { @IsUUID() version_id!: string; @IsString() @Length(1, 2000) goal!: string; }
export class ExperimentPlanDto { @IsObject() plan!: Record<string, unknown>; }
export class ExperimentRevisionDto extends ExperimentPlanDto { @IsInt() @Min(1) expected_revision!: number; }
export class ExperimentConfirmationDto {
  @IsInt() @Min(1) expected_revision!: number;
  @Matches(/^[a-f0-9]{64}$/) plan_hash!: string;
}
export class ExperimentTrainingDto { @IsUUID() plan_id!: string; @Matches(/^[a-f0-9]{64}$/) plan_hash!: string; }
export class ExperimentFinalizeDto { @Matches(/^[a-f0-9]{64}$/) freeze_hash!: string; }
export class ExperimentPredictDto extends ExperimentFinalizeDto { @IsUUID() version_id!: string; }
export class ExperimentArchiveDto { @IsIn(['complete','reference']) mode!: string; }
