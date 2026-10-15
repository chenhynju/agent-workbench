"""Control-plane contracts: importing this module never imports PyTorch."""
import json
import re
from typing import Literal

from pydantic import Field, model_validator

from app.workbench.ml.contracts import Budget, Candidate, ExperimentPlan, Strict


def validate_execution_packet(packet):
    """Validate the fixed compute protocol before importing any framework.

    This is structural validation, not tenant authorization or checkpoint trust.
    The controller must still verify the frozen plan and parent job ownership.
    """
    if not isinstance(packet, dict):
        raise ValueError('invalid_torch_execution_packet')
    action = packet.get('action')
    fields = {
        'train': ({'action', 'plan', 'train', 'validation', 'split'}, {'stop_after_epoch'}),
        'resume': ({'action', 'plan', 'train', 'validation', 'split', 'checkpoint', 'checkpoint_sha256'}, {'stop_after_epoch'}),
        'test': ({'action', 'plan', 'rows', 'checkpoint', 'checkpoint_sha256'}, set()),
        'predict': ({'action', 'plan', 'rows', 'checkpoint', 'checkpoint_sha256'}, set()),
    }
    if not isinstance(action, str) or action not in fields:
        raise ValueError('invalid_torch_execution_action')
    required, optional = fields[action]
    if required - packet.keys() or packet.keys() - required - optional:
        raise ValueError('invalid_torch_execution_fields')
    plan = TorchPlan.model_validate_json(json.dumps(packet['plan'], allow_nan=False))
    plan.confirmable()
    if 'stop_after_epoch' in packet:
        boundary = packet['stop_after_epoch']
        if type(boundary) is not int or not 1 <= boundary <= plan.training.epochs:
            raise ValueError('invalid_torch_epoch_boundary')
    if action != 'train':
        if not isinstance(packet['checkpoint'], str) or not 1 <= len(packet['checkpoint']) <= 12_000_000:
            raise ValueError('invalid_torch_checkpoint_envelope')
        checksum = packet['checkpoint_sha256']
        if not isinstance(checksum, str) or not re.fullmatch(r'[0-9a-f]{64}', checksum):
            raise ValueError('invalid_torch_checkpoint_checksum')
    return plan


class ModelOptions(Strict):
    hidden_dims: list[int] = Field(default_factory=lambda: [32, 16], min_length=1, max_length=2)
    dropout: float = Field(default=0.0, ge=0, le=0.5)

    @model_validator(mode='after')
    def bounded(self):
        if any(type(width) is not int or not 2 <= width <= 128 for width in self.hidden_dims):
            raise ValueError('torch_hidden_width_limit')
        return self


class TrainingOptions(Strict):
    epochs: int = Field(default=30, ge=1, le=50)
    batch_size: Literal[16, 32, 64] = 32
    learning_rate: float = Field(default=0.01, gt=0, le=0.1)
    weight_decay: float = Field(default=0.0, ge=0, le=1)
    patience: int = Field(default=8, ge=1, le=50)
    gradient_clip: float = Field(default=1.0, gt=0, le=10)
    optimizer: Literal['adam', 'sgd'] = 'adam'
    num_workers: Literal[0] = 0
    checkpoint_policy: Literal['epoch-boundary-v1'] = 'epoch-boundary-v1'


class TorchPlan(ExperimentPlan):
    engine: Literal['torch'] = 'torch'
    template: Literal['tabular-mlp-v1'] = 'tabular-mlp-v1'
    resource_profile: Literal['local-torch-cpu-development-v1'] = 'local-torch-cpu-development-v1'
    candidates: list[Candidate] = Field(default_factory=lambda: [Candidate(algorithm='linear')], min_length=1, max_length=1)
    budget: Budget = Field(default_factory=lambda: Budget(fits=3, wall_seconds=300, memory_mb=1024, encoded_features=128))
    model: ModelOptions = Field(default_factory=ModelOptions)
    training: TrainingOptions = Field(default_factory=TrainingOptions)

    @model_validator(mode='after')
    def cpu_profile(self):
        if self.candidates[0].algorithm != 'linear' or self.budget.fits < 3:
            raise ValueError('torch_dummy_linear_and_mlp_budget_required')
        if not 512 <= self.budget.memory_mb <= 1024 or self.budget.wall_seconds > 300 or self.budget.encoded_features > 128:
            raise ValueError('torch_cpu_profile_limit')
        return self

    def confirmable(self):
        TorchPlan.model_validate_json(self.model_dump_json())
        if self.questions:
            raise ValueError('unanswered_questions')
        return self.digest()

    def baseline_plan(self):
        payload = self.model_dump(mode='json', exclude={'engine', 'template', 'model', 'training'})
        payload['resource_profile'] = 'local-cpu-development-v1'
        return ExperimentPlan.model_validate_json(json.dumps(payload))
