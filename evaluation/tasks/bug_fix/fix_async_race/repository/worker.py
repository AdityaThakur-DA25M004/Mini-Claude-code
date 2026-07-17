import asyncio
from asyncio import QueueEmpty

async def worker(queue: asyncio.Queue, results: list):
    while True:
        try:
            # Use get_nowait() to check for items without blocking
            item = queue.get_nowait() 
            
            if item is None:
                # Sentinel received, break the loop
                break

            results.append(item)
            queue.task_done()
        except QueueEmpty:
            # Queue was empty. Yield control briefly to allow other tasks/workers to run.
            await asyncio.sleep(0) # Use sleep(0) for yielding instead of fixed time
        except Exception as e:
             print(f"Worker encountered an unexpected error: {e}")
             break

async def run_workers(items: list) -> list:
    queue = asyncio.Queue()
    for item in items:
        await queue.put(item)
    # Add a sentinel per worker to ensure all exit
    for _ in range(2):
        await queue.put(None)
    results = []
    workers = [worker(queue, results) for _ in range(2)]

    # Wait for workers to process items and receive sentinels until they naturally finish.
    await asyncio.gather(*workers)

    return results