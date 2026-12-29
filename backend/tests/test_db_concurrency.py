"""Many survivors at once: concurrent sessions reading and writing their state must all succeed.

A concurrency check for the storage layer (30 sessions, 5 read-modify-write turns each). The agent evaluation hit
"database is locked" with 6 interviews at a time on a heavily loaded machine; the busy timeout is now 30 s and no
transaction is held open across a network call (similarity.ensure_community_embeddings).
"""

import asyncio

from app import sessions


async def test_concurrent_read_modify_write_sessions_all_succeed():
    async def survivor(i: int) -> str:
        sid = (await sessions.create_session()).id
        for turn in range(5):
            state = await sessions.load_state(sid)
            state.setdefault("transcript", []).append({"role": "user", "text": f"message {turn} from {i}"})
            await sessions.save_state(sid, state)
            await asyncio.sleep(0)
        return sid

    sids = await asyncio.gather(*(survivor(i) for i in range(30)))
    assert len(set(sids)) == 30
    for sid in sids:
        assert len((await sessions.load_state(sid))["transcript"]) == 5
