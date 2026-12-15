"""Run-local proof for C6 parents. A flat list or a format flag is never proof."""


class StatementProjection:
    """Only the checked per-sentence selection can supply an aggregate."""

    def __init__(self):
        self._questions: dict[str, tuple[str, ...]] = {}
        self._conclusion: tuple[str, ...] | None = None

    def restore(self, raw, prepared, path, review, *, conclusion=False):
        # Delayed import keeps the C3 contracts independent of C6 execution.
        from .case_followup_output import restore_statement_unit, uses_final_statements

        row = restore_statement_unit(raw, prepared, path, review, conclusion=conclusion)
        if uses_final_statements(prepared) and prepared["case_boundary"].get("stage") == "C6":
            if conclusion:
                self._conclusion = tuple(row["support_ids"])
            elif isinstance(row.get("id"), str):
                self._questions[row["id"]] = tuple(row["evidence_ids"])
        return row

    @staticmethod
    def validate(value, handler, info):
        projection = info.context
        if not isinstance(projection, StatementProjection):
            return handler(value)
        expected = (projection._conclusion if info.field_name == "support_ids"
                    else projection._questions.get(info.data.get("id")))
        if expected is None:
            # Includes the program-owned coverage answer and historical flat inputs.
            return handler(value)
        if not isinstance(value, list) or tuple(value) != expected:
            raise ValueError("c6_statement_projection_mismatch")
        # Each element was already checked as a StrictStr against the frozen
        # dictionary. The union cannot exceed its distinct, visible sources.
        return list(expected)
