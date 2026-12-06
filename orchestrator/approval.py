"""Human-in-the-loop gate. The orchestrator thread blocks here until a human decides."""
import threading


def auto_approve(ctx, patch) -> bool:
    """For tests / non-interactive use only."""
    return True


class ApprovalGate:
    def __init__(self, timeout: int = 900):
        self.timeout = timeout
        self._slots: dict[str, dict] = {}

    def __call__(self, ctx, patch) -> bool:
        slot = {"event": threading.Event(), "approved": False, "patch": patch.id}
        self._slots[ctx.id] = slot
        ctx.set_pending(patch.id)
        decided = slot["event"].wait(self.timeout)
        self._slots.pop(ctx.id, None)
        ctx.set_pending(None)
        return bool(decided and slot["approved"])

    def decide(self, run_id: str, patch_id: str, approved: bool) -> bool:
        slot = self._slots.get(run_id)
        if not slot or slot["patch"] != patch_id:
            return False
        slot["approved"] = approved
        slot["event"].set()
        return True
