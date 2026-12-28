"""Answer `run` questions from the execution report and the files it names."""

from __future__ import annotations

from clo.models.plugin import (
    AnswerValue,
    Identity,
    Observation,
    ObservationRequest,
    OutputRecord,
    Provenance,
    Question,
    Settings,
    Subject,
)

from comfy_opt.plugin.catalog import BY_ID, MeasurementSpec, OutputFile, Unavailable


class _Run:
    """One observation request: its subjects, the files it names and the answers it owes."""

    def __init__(self, request: ObservationRequest, identity: Identity) -> None:
        self.request = request
        self.identity = identity
        self._files: dict[str, OutputFile] = {}

    def answers(self) -> list[Observation]:
        return [
            self._answer(asked, subject, output)
            for asked in self.request.questions
            if asked.source == "run"
            for subject, output in self._subjects(asked)
        ]

    def _subjects(self, asked: Question) -> list[tuple[Subject, OutputRecord | None]]:
        execution_id = self.request.request.execution_id
        result = self.request.result
        if asked.subject_scope == "execution":
            return [(Subject(execution_id=execution_id), None)]
        if asked.subject_scope == "sample":
            return [
                (Subject(execution_id=execution_id, sample_id=sample.sample_id), None)
                for sample in result.samples
            ]
        return [
            (
                Subject(
                    execution_id=execution_id,
                    sample_id=output.sample_id,
                    output_id=output.output_id,
                ),
                output,
            )
            for output in result.outputs
        ]

    def _answer(
        self, asked: Question, subject: Subject, output: OutputRecord | None
    ) -> Observation:
        spec = BY_ID.get(asked.measurement) if asked.measurement else None
        value: AnswerValue | None = None
        reason = _refusal(asked, spec)
        if reason is None and spec is not None:
            try:
                value = self._measure(spec, output)
                reason = _out_of_range(asked, value)
            except Unavailable as error:
                reason = str(error)
        available = reason is None
        return Observation(
            subject=subject,
            question_id=asked.question_id,
            source="run",
            availability="available" if available else "unavailable",
            value=value if available else None,
            reason=reason,
            provenance=Provenance(
                plugin=self.identity.plugin,
                revision=self.identity.revision,
                measurement=spec.measurement_id if spec else None,
                settings={**(spec.settings if spec else {}), **self._settings(subject)},
            ),
        )

    def _settings(self, subject: Subject) -> Settings:
        """The reporting sample's reported settings; an execution has none."""
        for sample in self.request.result.samples:
            if sample.sample_id == subject.sample_id:
                return {"sample": sample.settings}
        return {}

    def _measure(self, spec: MeasurementSpec, output: OutputRecord | None) -> AnswerValue:
        if spec.of_execution is not None:
            return spec.of_execution(self.request.result)
        if spec.of_file is not None and output is not None:
            return spec.of_file(self._file(output))
        raise Unavailable(f"{spec.measurement_id!r} cannot be measured for this subject")

    def _file(self, output: OutputRecord) -> OutputFile:
        if output.output_id not in self._files:
            self._files[output.output_id] = OutputFile(
                self.request.request.output_dir, output.path
            )
        return self._files[output.output_id]


def observe_run(request: ObservationRequest, identity: Identity) -> list[Observation]:
    """One observation per `run` question and subject; an unanswerable one is unavailable."""
    return _Run(request, identity).answers()


def _refusal(asked: Question, spec: MeasurementSpec | None) -> str | None:
    if asked.measurement is None:
        return "the question names no measurement"
    if spec is None:
        return f"the measurement {asked.measurement!r} is not declared by this plugin"
    if spec.scope != asked.subject_scope:
        return (
            f"{spec.measurement_id!r} answers at {spec.scope} scope, "
            f"not {asked.subject_scope} scope"
        )
    if spec.answer_type != asked.answer_type:
        return (
            f"{spec.measurement_id!r} returns {spec.answer_type}, "
            f"not the {asked.answer_type} asked for"
        )
    return None


def _out_of_range(asked: Question, value: AnswerValue) -> str | None:
    bounds = asked.bounds
    if bounds is not None and not isinstance(value, bool | str):
        if bounds.min is not None and value < bounds.min:
            return f"the value {value} is below the minimum {bounds.min}"
        if bounds.max is not None and value > bounds.max:
            return f"the value {value} is above the maximum {bounds.max}"
    if asked.allowed_values is not None and value not in asked.allowed_values:
        return f"the value {value!r} is not among the allowed values"
    return None
