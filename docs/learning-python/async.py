import asyncio
import time

"""
并发执行不仅取决于协程内部有没有挂起点, 更取决于"事件循环里有没有其它就绪任务可以调度"
挂起点 ≠ 并发
可挂起(Suspendable)     协程内部有 await 真挂起点, 能主动让出控制权
并发执行(Concurrent)    多个任务同时存在于事件循环中, 互相交替执行

- async 定义协程函数, 直接调用时返回协程对象, 必须由 asyncio.run() 运行
- await 可等待对象(Awaitables), 协程对象, Future 对象, Task 对象
    - 只是让出控制权给事件循环, 并发执行要看事件循环中有没有其它就绪任务可以调度
- asyncio.create_task() 把一个协程包装成 Task 立即调度到事件循环并发执行，并返回 Task，不等待它完成
- asyncio.gather() 把多个 awaitable（协程，Task，Future）并发执行，并等待它们全部完成，按输入顺序返回结果列表
- asyncio.wait() 等待任务列表全部完成
- asyncio.run() 运行协程对象， 内部调用 asyncio.Runner() 创建事件循环上下文管理器
    - asyncio.Runner() 创建事件循环上下文管理器
- asyncio.TaskGroup() 创建任务组上下文管理器, 并等待组内的所有任务完成
- asyncio.timeout(delay) 创建超时上下文管理器
- asyncio.as_completed(fs) 创建一个迭代器, 用于迭代已完成的任务
- asyncio.to_thread() 创建一个线程来运行给定的函数, 并返回一个 Future 对象
async for 用于迭代异步可迭代对象 (实现了 __aiter__ 的对象), 只能用在 async 协程函数中, 否则报错
async with 用于获取异步上下文管理器, 只能用在 async 协程函数中, 否则报错
"""


async def foo():
    print('foo step 1')
    await asyncio.sleep(2)
    print('foo step 2   ')
    return 'foo'


async def bar():
    print('bar step 3')
    await asyncio.sleep(1)
    print('bar step 4')
    return 'bar'


# 直接调用协程函数返回协程对象
# print(foo(), bar())
print('-' * 30)

print(r'''
方式1: 已过时
使用 asyncio.ensure_future() 创建 Future 对象
使用 asyncio.get_event_loop() 获取事件循环
使用 asyncio.wait() 等待任务列表全部完成
使用 loop.run_until_complete() 事件循环执行任务列表

works = [
    asyncio.ensure_future(foo()),
    asyncio.ensure_future(bar())
]
loop = asyncio.get_event_loop()
loop.run_until_complete(asyncio.wait(works))
print(works[0].result(), works[1].result())
''')
works = [
    asyncio.ensure_future(foo()),
    asyncio.ensure_future(bar())
]
loop = asyncio.get_event_loop()
loop.run_until_complete(asyncio.wait(works))
print(works[0].result(), works[1].result())
print('-' * 30)

print('使用 asyncio.run() 运行协程对象')
print(r'''
方式2:
使用 asyncio.create_task() 创建 Task 对象加入任务调度列表

async def main():
    task1 = asyncio.create_task(foo())
    task2 = asyncio.create_task(bar())
    ret1 = await task1  # 等待任务对象完成
    ret2 = await task2
    print(ret1, ret2)

asyncio.run(main())
''')


async def main():
    task1 = asyncio.create_task(foo())
    task2 = asyncio.create_task(bar())
    ret1 = await task1  # 等待任务对象完成
    ret2 = await task2
    print(ret1, ret2)


asyncio.run(main())
print('-' * 10)
print(r'''
main 调用 await foo(), foo 开始执行, 遇到 await asyncio.sleep(2) 挂起, 让出控制权;
事件循环发现整个程序中只有 main 这个任务, 而 main 正卡在 await foo() 处等待 foo 的结果.
因此下面代码会按顺序输出结果 1, 2, 3, 4

async def main():
    ret1 = await foo()
    ret2 = await bar()
    print(ret1, ret2)

asyncio.run(main())
''')


async def main():
    ret1 = await foo()
    ret2 = await bar()
    print(ret1, ret2)


asyncio.run(main())
print('-' * 10)
print(r'''
asyncio 调度任务时, 根据任务被添加到任务列表的顺序来调度, 跟 await 等待的顺序无关
''')


async def foo1():
    print('foo1 step 1...')  # 4
    await asyncio.sleep(1)
    print('foo1 step 2...')  # 8
    return 'foo1'


async def bar1():
    print('bar1 step 1...')  # 5
    await asyncio.sleep(0.5)
    print('bar1 step 2...')  # 6
    return 'bar1'


async def main():
    print('添加 foo1 任务...')  # 1
    task1 = asyncio.create_task(foo1())
    print('添加 bar1 任务...')  # 2
    task2 = asyncio.create_task(bar1())
    print('等待 bar1 任务...应该先输出 bar1, 实际执行时输出的是 foo1')  # 3
    # 等待 bar1 任务时, 应该先执行 task2, 实际执行时先执行 foo1 任务
    ret2 = await task2
    print('等待 foo1 任务...')  # 7
    ret1 = await task1
    print('任务完成', ret2, ret1)  # 9


asyncio.run(main())
print('-' * 30)

print(r'''
方式3:
使用 asyncio.create_task() 创建 Task 对象加入任务调度列表
使用 asyncio.wait() 等待任务列表全部完成

async def main():
    task_lists = [
        asyncio.create_task(foo()),
        asyncio.create_task(bar())
    ]
    done, pending = await asyncio.wait(task_lists)
    print(done, pending)
    for task in done:
        print(task.result())

asyncio.run(main())
''')


async def main():
    task_lists = [
        asyncio.create_task(foo()),
        asyncio.create_task(bar())
    ]
    done, pending = await asyncio.wait(task_lists)
    print(done, pending)
    for task in done:
        print(task.result())


asyncio.run(main())
print('-' * 30)

print(r'''
方式4:
使用 asyncio.gather() 聚合多个协程对象或任务对象加入任务调度列表

async def main():
    # 聚合多个协程对象
    ret = await asyncio.gather(foo(), bar())
    print(ret)

asyncio.run(main())
''')


async def main():
    # 聚合多个协程对象
    ret = await asyncio.gather(foo(), bar())
    print(ret)


asyncio.run(main())
print('-' * 10)

print(r'''
方式4-1:
使用 asyncio.create_task() 创建任务对象
使用 asyncio.gather() 聚合多个协程对象或任务对象加入任务调度列表

async def main():
    task1 = asyncio.create_task(foo())
    task2 = asyncio.create_task(bar())
    # 聚合多个任务对象
    ret = await asyncio.gather(task1, task2)
    print(ret)

asyncio.run(main())
''')


async def main():
    task1 = asyncio.create_task(foo())
    task2 = asyncio.create_task(bar())
    # 聚合多个任务对象
    ret = await asyncio.gather(task1, task2)
    print(ret)


asyncio.run(main())
print('-' * 30)

print(r'''
方式5:
使用 asyncio.TaskGroup() 创建任务组上下文管理器, 并等待组内的所有任务完成

async def main():
    async with asyncio.TaskGroup() as tg:
        task1 = tg.create_task(foo())
        task2 = tg.create_task(bar())

    print('all tasks completed...', task1.result(), task2.result())

asyncio.run(main())
''')


async def main():
    async with asyncio.TaskGroup() as tg:
        task1 = tg.create_task(foo())
        task2 = tg.create_task(bar())

    print('all tasks completed...', task1.result(), task2.result())


asyncio.run(main())
print('-' * 30)

print(r'''
方式6:
使用 asyncio.timeout(delay) 创建超时上下文管理器

async def main():
    try:
        async with asyncio.timeout(0.3):
            task1 = asyncio.create_task(foo())
            await task1
    except asyncio.TimeoutError:
        print('asyncio.TimeOutError: ')
    else:
        print('all tasks completed...', task1.result())

asyncio.run(main())
''')


async def main():
    try:
        async with asyncio.timeout(0.3):
            task1 = asyncio.create_task(foo())
            await task1
    except asyncio.TimeoutError:
        print('asyncio.TimeOutError: ')
    else:
        print('all tasks completed...', task1.result())


asyncio.run(main())
print('-' * 10)
print(r'''
asyncio.timeout_at(when) 创建超时上下文管理器, when 是一个时间戳
''')
print('-' * 30)

print(r'''
方式7:
使用 asyncio.as_completed() 创建一个迭代器, 用于迭代已完成的任务

async def main():
    task1 = asyncio.create_task(foo())
    task2 = asyncio.create_task(bar())
    for task in asyncio.as_completed([task1, task2]):
        ret = await task
        print('task completed:', ret)

asyncio.run(main())
''')


async def main():
    task1 = asyncio.create_task(foo())
    task2 = asyncio.create_task(bar())
    for task in asyncio.as_completed([task1, task2]):
        ret = await task
        print('task completed:', ret)


asyncio.run(main())
print('-' * 30)

print(r'''
方式8:
使用 asyncio.to_thread() 创建一个线程来运行给定的函数, 并返回一个 Future 对象

def blocking_io():
    print(f'start blocking_io at {time.strftime("%X")}')
    time.sleep(1)
    print(f'finished blocking_io at {time.strftime("%X")}')


async def main():
    await asyncio.gather(
        asyncio.to_thread(blocking_io),
        asyncio.sleep(1)
    )
    print(f'finished main at {time.strftime("%X")}')

asyncio.run(main())
''')


def blocking_io():
    print(f'start blocking_io at {time.strftime("%X")}')
    time.sleep(1)
    print(f'finished blocking_io at {time.strftime("%X")}')


async def main():
    await asyncio.gather(
        asyncio.to_thread(blocking_io),
        asyncio.sleep(1)
    )
    print(f'finished main at {time.strftime("%X")}')


asyncio.run(main())
print('-' * 30)

print(r'''
asyncio.Runner() 创建事件循环上下文管理器

async def main():
    await asyncio.sleep(2)
    print('hello asyncio.Runner() 事件循环上下文管理器')


with asyncio.Runner() as runner:
    runner.run(main())
''')


async def main():
    await asyncio.sleep(2)
    print('hello asyncio.Runner() 事件循环上下文管理器')


with asyncio.Runner() as runner:
    runner.run(main())

print('-' * 10)

print(r'''
async with 用于获取异步上下文管理器
只能用在 async 协程函数中, 否则报错: Use of "async" not allowed outside of async function

async def main():
    async with asyncio.Lock() as lock:
        print('async with lock 1...')
        await asyncio.sleep(2)
        print('async with lock 2...')

asyncio.run(main())
''')


async def main():
    async with asyncio.Lock() as lock:
        start = time.perf_counter()
        print('async with lock 1...')
        await asyncio.sleep(2)
        print('async with lock 2...')
        end = time.perf_counter()
        print(f'cost time: {end - start}')


asyncio.run(main())
print('-' * 10)

print(r'''
async for 用于迭代异步可迭代对象 (实现了 __aiter__ 的对象), 不是直接迭代协程或 gather 的返回值
gather() 返回的是「单个协程」, 应 await; 若要用 async for, 需借助 async 生成器等产出异步迭代
只能在 async 协程函数中使用, 否则报错: Use of "async" not allowed outside of async function

async def gather_async_iter():
    """把 await gather 的结果逐个 yield, 得到异步迭代器供 async for 使用。"""
    for value in await asyncio.gather(foo(), bar()):
        yield value


async def main():
    async for item in gather_async_iter():
        print(item)

asyncio.run(main())
''')


async def gather_async_iter():
    """把 await gather 的结果逐个 yield, 得到异步迭代器供 async for 使用。"""
    for value in await asyncio.gather(foo(), bar()):
        yield value


async def main():
    async for item in gather_async_iter():
        print(item)

    # 使用 aiter 获取异步迭代器
    # async_iter = aiter(gather_async_iter())
    # 使用 anext 获取异步迭代器的下一个值
    # ret = await anext(gather_async_iter())
    # print(ret)


asyncio.run(main())
print('-' * 30)

print(r'''
asyncio.Queue 是一个异步队列, 用于生产者-消费者模型
''')
queue = asyncio.Queue(maxsize=5)


async def producer():
    for i in range(10):
        await queue.put(i)
        await asyncio.sleep(0.5)
        print(f'\033[0;34mproduced\033[0m {i}')


async def consumer():
    for _ in range(10):
        item = await queue.get()
        await asyncio.sleep(1)
        print(f'\033[0;32mconsumed\033[0m {item}')


async def main():
    await asyncio.gather(producer(), consumer())


asyncio.run(main())
print('-' * 30)

# async def main():
#     print('main step m1')
#     loop = asyncio.get_event_loop()
#     future = loop.run_in_executor(None, foo)
#     ret = await asyncio.wait([future])
#     print(ret)
#     print('main step m2')

# asyncio.run(main())
# print('-' * 30)
