import asyncio
from worker import run_workers

def test_run():
    async def main():
        items = [1, 2, 3, 4]
        results = await run_workers(items)
        return results

    expected_results = {1, 2, 3, 4}
    actual_results = asyncio.run(main())
    assert sorted(actual_results) == sorted(expected_results)