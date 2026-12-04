"""Replay application orderings with CPython 3.5's original asyncio."""
import asyncio
import json
import sys


def replay(order):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    queue = asyncio.Queue(loop=loop)
    task = None
    steps = []
    try:
        for action in order:
            if action == "Register":
                task = loop.create_task(queue.get())
                loop.run_until_complete(asyncio.sleep(0, loop=loop))
                assert not task.done() and queue.empty()
                observation = "reader blocked"
            elif action == "Publish":
                queue.put_nowait(1)
                queue.put_nowait(2)
                observation = "published 1,2"
            elif action == "Cancel":
                observation = task.cancel()
            elif action == "Resume":
                loop.run_until_complete(asyncio.sleep(0, loop=loop))
                assert task.done()
                observation = "cancelled" if task.cancelled() else task.result()
            else:
                raise ValueError(action)
            steps.append({"action": action, "observation": observation})
        assert task.done()
        delivered = [] if task.cancelled() else [task.result()]
        recovered = []
        while not queue.empty():
            recovered.append(queue.get_nowait())
        return {"order": order, "steps": steps, "reader_cancelled": task.cancelled(),
                "delivered": delivered, "recovered": recovered,
                "violation": delivered + recovered != [1, 2]}
    finally:
        loop.close()
        asyncio.set_event_loop(None)


if __name__ == "__main__":
    print(json.dumps({"runtime": sys.version.split()[0], "asyncio": asyncio.__file__,
                      "replays": [replay(order) for order in json.load(sys.stdin)]}))
