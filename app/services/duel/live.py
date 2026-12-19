from app.services.duel.hub import DuelHub
from app.services.duel.store import DuelStore

#: The one hub of this process: the socket plays on it, the REST side reads its queues.
duel_hub = DuelHub(DuelStore())
