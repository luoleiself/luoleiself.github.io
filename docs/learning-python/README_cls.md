## abc

> 抽象类是一种只能被继承不能被实例化的类, 规定子类必须要实现哪些方法, 强制子类必须遵守统一的代码规范.

该模块提供了用于定义抽象类的基类 ABC(Abstract Base Class).

- ABC, 抽象基类, 定义抽象类都继承此类.
- @abstractmethod 抽象方法装饰器.

## 数据类

- 使用 @dataclass 装饰器
- 解释器自动生成 `__init__`、`__repr__`、`__eq__`、`__hash__` 方法

## 类

- 实例化类时, 如果既不是数据类, 继承的父类也没有 `__init__` 方法, 传入的参数将被忽略
- 数据类, 主要用于存储数据, 适合作为数据容器
    - API 请求/响应
    - 数据库表映射（轻量级）
    - 配置参数类
    - 函数返回的复合数据
- 普通类, 主要定义对象行为, 属性只是辅助, 适合行为驱动的对象
    - 业务逻辑
    - 管理器、客户端
    - 抽象基类、接口
    - 有复杂生命周期的对象

- `__new__` 创建并返回一个新的实例, 第一个参数为 cls 类本身
    - 必须返回实例, 如果不返回实例则不会调用 `__init__` 方法
    - 在 `__init__` 方法执行之前调用

```python
class Animal:
    _instance = None

    # 先调用
    # 实现单例模式
    def __new__(cls, *args, **kwargs):
        print('Animal __new__...')
        if cls._instance is None:
            print('创建唯一实例')
            cls._instance = super().__new__(cls)
        return cls._instance

    # 初始化实例
    def __init__(self, *args, **kwargs):
        print('Animal __init__...')
        self.args = args
        self.kwargs = kwargs


ani = Animal(1, 2, 3, x=10, y=20)
print(f'ani = {ani}')
# Animal __new__...
# Animal __init__...
# ani = <__main__.Animal object at 0x0000023215769D90>
```

- `__init__` 非必需的初始化实例属性的方法, 第一个参数为 self 实例本身
    - 没有返回值或者返回 None
    - 如果定义了初始化方法和参数, 则必须传入参数否则报错
    - 如果子类没有定义初始化方法, python 自动调用父类的初始化方法完成属性绑定
    - 如果实例化未定义初始化方法的子类时, 参数必须符合父类初始化方法参数的要求

```python
class Cat:
    def __init__(self, name):
        self.name = name


another_cat = Cat('green miao')  # 如果定义了初始化方法和参数则必须传入
another_cat.name
# 'green miao'
a_cat = Cat()


# Traceback (most recent call last):
#   File "<stdin>", line 1, in <module>
# TypeError: Cat.__init__() missing 1 required positional argument: 'name'

# 继承 - 初始化
class Quote:
    def __init__(self, person, words):
        self.person = person
        self.words = words

    def who(self):
        return self.person

    def says(self):
        return self.words + '.'


class QuestionQuote(Quote):
    def says(self):
        return self.words + '?'


class ExclamationQuote(Quote):
    def says(self):
        return self.words + '!'


class SubQuestionQuote(QuestionQuote):
    def says(self):
        return self.words + '??'


def who_says(obj):
    print(f'{obj.who()} says: {obj.says()}')


hunter = Quote('Elmer Fudd', 'I\'m hunting wabbits')
# 如果子类没有定义初始化方法, python 自动调用父类的初始化方法完成属性绑定
hunter1 = QuestionQuote('Bugs Bunny', 'What\'s up, doc')
hunter2 = ExclamationQuote('Daffy Duck', 'It\'s rabbit season')
who_says(hunter)
who_says(hunter1)
who_says(hunter2)
print('-' * 10)
# TypeError: Quote.__init__() takes 3 positional arguments but 4 were given
hunter3 = SubQuestionQuote('Jerry', 'It\'s Tom', 'good')
who_says(hunter3)
```

### 自省

通过一定的机制查询到对象的内部结构

### 内置属性(魔法属性)

- `__name__` 标识函数、模块、包的名称
    - 直接运行文件时为 `__main__` 否则值为所在的模块名
- `__all__` 是一个列表, 用于定义当使用 `from module_name import *` 时, 哪些名称可以被导入
    - 在 `__init__.py` 文件中使用限制包级的导入行为
    - 在 模块中 使用时限制模块的导入行为
- `__file__` 当前文件的路径
- `__doc__` 文档字符串
- `__package__` 包名
- `__slots__` 限制属性(内存优化)
- `__version__` 版本号
- `__author__`  作者

- `__dict__` 存储对象属性的名称空间
    - 实例: 实例对象自身的属性, 不包含类属性、方法，可读写
    - 类: 类属性、方法、装饰器描述符等, 不能直接修改
    - 模块: 模块中定义的所有名称(变量, 函数， 类, 导入的模块等)

```python
# __dict__ 存储对象的命名空间
class Person:
    species = 'Human'

    def __init__(self, name):
        self.name = name

    @property
    def new_name(self):
        return self.name

    @classmethod
    def cls_method(cls):
        print(f'class Person method...')

    @staticmethod
    def static_method():
        print(f'static method...')

    def say_hello(self):
        print(f'{self.name} say hello!')


p = Person('Jerry')
print(f'p.__dict__ {p.__dict__}')  # 实例自身的属性
p.say_hello()
print(f'Person.__dict__ {Person.__dict__}')  # 类属性、方法、装饰器描述符等
print(f'moduleName.__dict__ {select.__dict__}')  # 模块中定义的所有名称
print('-' * 10)

# p.__dict__ {'name': 'Jerry'}
# Jerry say hello!
# Person.__dict__ {'__module__': '__main__', 'species': 'Human', '__init__': <function Person.__init__ at 0x000001BC44D95120>, 'new_name': <property object at 0x000001BC44D98540>, 'cls_method': <classmethod(<function Person.cls_method at 0x000001BC44D95260>)>, 'static_method': <staticmethod(<function Person.static_method at 0x000001BC44D95300>)>, 'say_hello': <function Person.say_hello at 0x000001BC44D953A0>, '__dict__': <attribute '__dict__' of 'Person' objects>, '__weakref__': <attribute '__weakref__' of 'Person' objects>, '__doc__': None}
# moduleName.__dict__ {'__name__': 'select', '__doc__': 'This module supports asynchronous I/O on multiple file descriptors.\n\n*** IMPORTANT NOTICE ***\nOn Windows, only sockets are supported; on Unix, all file descriptors.', '__package__': '', '__loader__': <_frozen_importlib_external.ExtensionFileLoader object at 0x000001989F2D7260>, '__spec__': ModuleSpec(name='select', loader=<_frozen_importlib_external.ExtensionFileLoader object at 0x000001989F2D7260>, origin='D:\\uv\\python_install\\cpython-3.12.11-windows-x86_64-none\\DLLs\\select.pyd'), 'select': <built-in function select>, '__file__': 'D:\\uv\\python_install\\cpython-3.12.11-windows-x86_64-none\\DLLs\\select.pyd', 'error': <class 'OSError'>}
```

- `__class__` 标识创建对象的类
- `__bases__` 标识对象继承的父类

```python
# 内置类 list
type(list)
# <class 'type'>
list.__class__
# <class 'type'>
list.__bases__
# (<class 'object'>,)
l = list()
type(l)
# <class 'list'>
l.__class__
# <class 'list'>
l.__bases__  # 实例没有 __bases__ 属性
# Traceback (most recent call last):
#   File "<stdin>", line 1, in <module>
# AttributeError: 'list' object has no attribute '__bases__'. Did you mean: '__class__'?

type(type)
# <class 'type'>
type.__class__
# <class 'type'>
type.__bases__
# (<class 'object'>,)
type(object)
# <class 'type'>
object.__class__
# <class 'type'>
object.__bases__


# ()

class Person:
    pass


class Student(Person):
    pass


s1 = Student()
type(s1)
# <class '__main__.Student'>
s1.__class__
# <class '__main__.Student'>
s1.__bases__  # 实例没有 __bases__ 属性
# Traceback (most recent call last):
#   File "<stdin>", line 1, in <module>
# AttributeError: 'Student' object has no attribute '__bases__'. Did you mean: '__class__'?
type(Student)
# <class 'type'>
Student.__class__
# <class 'type'>
Student.__bases__
# (<class '__main__.Person'>,)
```

### 内置方法(魔法方法)

比较方法

- `__str__` 自定义返回实例的结果, 默认输出实例的内存地址
- `__lt__` 自定义实例的 < 比较, 返回 bool
- `__le__` 自定义实例的 <= 比较, 返回 bool
- `__gt__` 自定义实例的 >比较, 返回 bool
- `__ge__` 自定义实例的 >= 比较, 返回 bool
- `__eq__`  自定义实例的 == 比较, 返回 bool
- `__ne__`  自定义实例的 != 比较, 返回 bool

数学运算方法

- `__add__` 自定义实例的加法运算
- `__sub__` 自定义实例的减法运算
- `__mul__` 自定义实例的乘法运算
- `__floordiv__`  自定义实例的整除运算
- `__truediv__` 自定义实例的除法运算
- `__mod__` 自定义实例的取模运算
- `__pow__` 自定义实例的幂运算

- `__str__` 自定义实例的 print 函数的输出结果
- `__repr__`  自定义实例的回显
- `__len__` 自定义实例的获取长度
- `__bool__` 自定义实例的 bool 函数的返回结果
- `__contains__` 自定义实例的 in 运算符的返回结果

```python
class Word:
    def __init__(self, text):
        self.text = text

    def __eq__(self, other):
        return self.text.lower() == other.text.lower()

    def __str__(self):
        return f'python forever: {self.text}'

    def __repr__(self):
        return 'Word("' + self.text + '")'

    def __mul__(self, other):
        return self.text * other.text


first = Word('hello')
first  # 调用 __repr__ 内置方法
print(first)  # 调用 __str__ 内置方法
second = Word('HELLO')
print(f'first == second {first == second}')  # 比较两个实例

n1 = Word(4)
n2 = Word(5)
print(f'n1 * n2 {n1 * n2}')  # 计算两个实例的乘法
```

数据描述符的优先级最高, 给实例的不存在的属性赋值时不会直接存入实例的 `__dict__` 中

- `__get__`
- `__set__`
- `__delete__`

```python
class IntField:
    def __get__(self, instance, owner):
        return self.value

    def __set__(self, instance, value):
        if not isinstance(value, numbers.Integral):
            raise ValueError('int value need')
        if value < 0:
            raise ValueError('positive value need')
        self.value = value

    def __delete__(self, instance):
        pass


class User:
    age = IntField()  # 数据描述符
```

上下文管理器

- `__enter__` with 语句绑定这个方法返回的结果到 as 子句中指定的目标
- `__exit__`  退出与此对象相关的运行时上下文, 可以有返回值
    - 如果返回值可以被 `bool()` 转换为 True, 表示异常已被处理, 程序可以继续执行
    - 如果返回值可以被 `bool()` 转换为 False, 表示异常没有被处理, 程序将会中断

```python
# 实现 __enter__ 和 __exit__ 方法
class Sample:
    def __enter__(self):
        print('__enter__...')
        return self

    def __exit__(self, exec_type, exec_val, traceback):
        print('__exit__...')

    def do_something(self):
        print('doing')


with Sample() as s:
    s.do_something()

# __enter__...
# doing
# __exit__...

# 使用上下文装饰器和 yield
from contextlib import contextmanager


@contextmanager
def f_open(file_name):
    print('start...')  # acquire resource
    yield {}
    print('end...')  # release resource


with f_open('hello world') as f_o:
    print('with start...')

# start...
# with start...
# end..
```

迭代器方法

- `__iter__` 自定义实例返回迭代器对象
- `__next__`  自定义实例返回下一个值
- `__getitem__` 用于支持对象通过索引或键进行访问, obj\[key\] 或 obj\[index\]
    - 如果未实现 `__iter__` 方法时, 解释器将尝试通过此方法从索引 0 开始依次获取元素进行迭代
    - 使用切片时, 需要判断 key 是否为 slice 类型

```python
# 方式2: 在类内部实现迭代器协议
class Person:
    def __init__(self, name, age, gender, address):
        self.name = name
        self.age = age
        self.gender = gender
        self.address = address
        self.__index = 0  # 私有属性, 记录初始化状态
        self.__attrs = ['name', 'age', 'gender', 'address']

    def __iter__(self):
        self.__index = 0  # 每次迭代对象时, 重置状态
        return self

    def __next__(self):
        try:
            attr = self.__attrs[self.__index]
        except IndexError:
            raise StopIteration
        self.__index += 1
        return getattr(self, attr)


for emp in Person('tom', 18, 'male', 'beijing'):
    print(emp)


# tom
# 18
# male
# beijing

# 支持切片
class MyList:
    def __init__(self, data):
        self.data = data

    def __getitem__(self, key):
        # 判断 key 是否是切片类型
        if isinstance(key, slice):
            # indices 根据给定的长度, 计算切片边界并返回 start, end, step 元组
            return [self.data[i] for i in range(*key.indices(len(self.data)))]
        return self.data[key]


a = MyList([1, 2, 3, 4])
print(a[1:3])  # [2, 3]
```

- `__getattr__` 未找到属性时调用此方法
- `__getattribute__` 每次访问属性时都调用此方法, 优先级高于 `__getattr__`

```python
# __getattr__ 和 __getattribute__
class User:
    def __init__(self, name, info={}):
        self.name = name
        self.info = info

    # 未找到属性时调用此方法
    def __getattr__(self, item):
        return self.info[item]


print('__getattr__: 未找到属性时调用此方法')
u1 = User('Tom', {'age': 18, 'sex': 'male'})
print(f'u1.name {u1.name}')  # u1.name Tom
print(f'u1.age {u1.age}')  # u1.age 18
print(f'u1.sex {u1.sex}')  # u1.sex male
print('-' * 10)


class User2:
    def __init__(self, name, info={}):
        self.name = name
        self.info = info

    # 每次访问属性时都调用此方法
    def __getattribute__(self, item):
        return 'hello world'


print('__getattribute__: 每次访问属性时都调用此方法')
u2 = User2('Jerry', {'age': 20, 'sex': 'female'})
print(f'u2.name {u2.name}')  # u2.name hello world
print(f'u2.age {u2.age}')  # u2.age  hello world
print(f'u2.sex {u2.sex}')  # u2.sex  hello world
```

协程方法

- `__aiter__` 异步可迭代对象
- `__anext__` 异步迭代器对象

```python
# 自定义异步迭代器
class Reader:
    async def readline(self):
        ...

    def __aiter__(self):
        return self

    async def __anext__(self):
        val = await self.readline()
        if val == b'':
            raise StopAsyncIteration
        return val
```

- `__aenter__` 绑定异步上下文中返回的结果到 as 子句中指定的目标
- `__aexit__` 退出与此对象相关的运行时异步上下文

```python
# 自定义异步上下文管理器
import asyncio
from contextlib import asynccontextmanager


async def do_something():
    await asyncio.sleep(3)


class AsyncContextManager:
    async def __aenter__(self):
        print('AsyncContextManager entering context')
        await asyncio.sleep(1)
        return self

    async def __aexit__(self, exc_type, exc, tb):
        print('AsyncContextManager exiting context')
        await asyncio.sleep(1)


# 使用异步上下文装饰器和 yield
@asynccontextmanager
async def async_context_manager():
    print('async_context_manager entering context')
    await asyncio.sleep(1)
    yield {}
    print('async_context_manager exiting context')
    await asyncio.sleep(1)


async def main():
    # async for 和 async with 必须在 async 函数内执行, 否则会报错
    async with AsyncContextManager() as manager:
        await do_something()

    async with async_context_manager() as manager:
        await do_something()


asyncio.run(main())
```

- `__await__` 用于实现可等待对象的核心魔法函数, 必须返回一个迭代器
    - python 异步模型的底层实现思路是状态机+迭代器, 本质上把当前协程的控制流委托给这个迭代器, 直到它执行完毕并产出最终结果

```python
import asyncio

class DelayedResult:
    def __init__(self, seconds, value):
        self.seconds = seconds
        self.value = value

    def __await__(self):
        # 核心技巧：直接返回另一个 awaitable（如协程）的 __await__ 迭代器
        # 这样就把底层的挂起/恢复逻辑委托给了 asyncio.sleep
        return asyncio.sleep(self.seconds, result=self.value).__await__()

async def main():
    # 因为 DelayedResult 实现了 __await__，所以可以直接 await
    result = await DelayedResult(2, "Hello from custom awaitable!")
    print(result)

asyncio.run(main())
```

其他方法

- `__hash__` 自定义返回实例的 hash 值

- `__call__` 自定义实例支持函数调用方式

- `__dir__` 不接受任何参数, 并返回一个可迭代的字符串, 表示模块上可访问的名称. 此方法将覆盖内置函数 dir() 搜索
    - 如果对象存在 `__dir__()` 方法, 则调用此方法并且返回属性列表
    - 如果对象不存在 `__dir__()` 方法, 则 dir() 函数会尽力从对象的 `__dict__` 属性及其类型对象中收集信息

```python
dir(globals())
# ['__class__', '__class_getitem__', '__contains__', '__delattr__', '__delitem__', '__dir__', '__doc__', '__eq__', '__format__', '__ge__', '__getattribute__', '__getitem__', '__getstate__', '__gt__', '__hash__', '__init__', '__init_subclass__', '__ior__', '__iter__', '__le__', '__len__', '__lt__', '__ne__', '__new__', '__or__', '__reduce__', '__reduce_ex__', '__repr__', '__reversed__', '__ror__', '__setattr__', '__setitem__', '__sizeof__', '__str__', '__subclasshook__', 'clear', 'copy', 'fromkeys', 'get', 'items', 'keys', 'pop', 'popitem', 'setdefault', 'update', 'values']
```

### 私有属性

python 没有私有属性, 通过约定以 `__` 开头的属性标识为私有属性, 私有属性和私有方法只能在类的内部访问

- 使用 getter 和 setter, 仍然可以操作隐藏属性

```python
def get_name(self):
    return self.hidden_name


def set_name(self, value):
    self.hidden_name = value
```

- 使用内置函数 property() 允许将方法当作属性访问
- 使用装饰器 @property
    - @x.setter 修改属性
    - @x.deleter 删除属性

```python
# 使用 property 内置函数
class Person:
    # ...
    name = property(get_name, set_name)


# 使用装饰器
@property
def name(self):
    return self.hidden_name


@name.setter
def name(self, value):
    self.hidden_name = value


@name.deleter
def name(self):
    del self.hidden_name


# 只读属性
@property
def diameter(self):
    return 2 * self.radius
```

- 使用 `__` 起始定义内置属性, python 将内置属性增加 `_类名` 的前缀绑定到实例上
    - 单下划线开始的属性和方法约定私有, 但实际上是公开的, 子类可以重写
    - 双下划线开始的属性和方法名称修饰, 真正私有, 不想被子类意外重写
    - 双下划线起止的属性和方法保留给 python 内部使用, 不要自己创建

```python
class Duck:
    def __init__(self, name):
        self.__name = name

    @property
    def name(self):
        return self.__name

    @name.setter
    def name(self, value):
        self.__name = value

# 实例化后内置属性 __name 将变为 _Duck__name 绑定到实例上
```

### 类属性, 类方法和静态方法

- 类属性(成员属性)可以被继承, 修改类属性后只会影响实例未修改过的同名属性和新创建的实例
    - 实例修改和类同名的属性将覆盖类属性

```python
class Fruit:
    color = 'red'  # 类属性，所有实例共享


banana = Fruit()
print(f'Fruit.color {Fruit.color}')  # red
print(f'banana.color {banana.color}')  # red
print('-' * 10)
print(f'修改 Fruit.color = "yellow"')
Fruit.color = 'yellow'
print(f'Fruit.color {Fruit.color}')  # yellow
print(f'banana.color {banana.color}')  # yellow, 实例未修改过的同名属性也会变化
print('-' * 10)
print(f'修改 banana.color = "green"')
banana.color = 'green'
print(f'Fruit.color {Fruit.color}')  # yellow
print(f'banana.color {banana.color}')  # green
print('-' * 10)
print(f'修改 Fruit.color = "blue"')
Fruit.color = 'blue'
print(f'Fruit.color {Fruit.color}')  # blue
print(f'banana.color {banana.color}')  # green
print('-' * 10)
orange = Fruit()
print(f'Fruit.color {Fruit.color}')  # blue
print(f'orange.color {orange.color}')  # blue
```

- 类方法(成员方法)，使用 @classmethod 装饰器, 方法的第一个参数为类本身 cls, 所有实例共享
- 静态方法，使用 @staticmethod 装饰器, 不需要 self 和 cls 参数, 不需要实例化可以直接调用

```python
# 类方法
class A():
    count = 0

    def __init__(self):
        A.count += 1

    # 类方法, 所有实例共享
    @classmethod
    def toString(cls):
        print(f'class A has {cls.count} instances...')


class AA(A):
    pass


a = A()
b = A()
aa = AA()
AA.toString()


# 静态方法
class C:
    @staticmethod
    def go_home():
        print(f'class c static method go_home...')


C.go_home()  # 不需要实例化直接调用
```

## 多继承

- 访问自己不存在的属性或方法时, 优先使用最先继承的父类的属性和方法
    - 搜索过程从左往右搜索 `__mro__` 列表, 按顺序优先匹配

菱形继承: A -> B -> D
-> C -> D

```python
class D:
    name = 'cls_D'


class B(D):
    # name = 'cls_B'
    pass


class C(D):
    name = 'cls_C'


class A(B, C):
    # name = 'cls_A'
    pass


a = A()
print(f'a.name {a.name}\nA.__mro__ {A.__mro__}')
# a.name cls_C
# A.__mro__ (<class '__main__.A'>, <class '__main__.B'>, <class '__main__.C'>, <class '__main__.D'>, <class 'object'>)
```

树形继承: A -> B -> D
-> C -> E

```python
class E:
    name = 'cls_E'


class D:
    name = 'cls_D'


class B(D):
    # name = 'cls_B'
    pass


class C(E):
    name = 'cls_C'


class A(B, C):
    # name = 'cls_A'
    pass


a = A()
print(f'a.name {a.name}\nA.__mro__ {A.__mro__}')


# a.name cls_D
# A.__mro__ (<class '__main__.A'>, <class '__main__.B'>, <class '__main__.D'>, <class '__main__.C'>, <class '__main__.E'>, <class 'object'>)

# 手动实现类实例化方法调用父类实例化方法
class A(B, C):
    def __init__(self):
        super().__init__()  # 第一个父类的实例化方法
        C.__init__(self)  # 指定类的实例化方法
```

### 多态

## 元类

metaclass 是创建类的类, 元类定义了类的行为

```python
def __init__(self, name):
    self.name = name


def greet(self):
    return f'Hello, I\'m {self.name}'


# type 创建 Person 类
Person = type(
    'Person', (), {
        'species': 'human',
        '__init__': __init__,
        'greet': greet
    }
)

p2 = Person('Tom')
p2.greet()
print('-' * 10)


# 函数创建类
def UpperMetaClass(class_name, class_bases, class_attrs):
    # 字典推导式将类属性非下划线开头的转换为大写
    new_attrs = dict(
        (key, value) if key.startswith('_') else (
            key.upper(), value
        ) for key, value in class_attrs.items()
    )
    return type(class_name, class_bases, new_attrs)


# 元类创建类
class UpperMetaClass(type):
    def __new__(cls, class_name, class_bases, class_attrs):
        # 字典推导式将类属性非下划线开头的转换为大写
        new_attrs = dict(
            (key, value) if key.startswith('_') else (
                key.upper(), value
            ) for key, value in class_attrs.items()
        )
        return super().__new__(cls, class_name, class_bases, new_attrs)


class Person(object, metaclass=UpperMetaClass):
    name = 'Tom'
    _age = 18


print(f'hasattr(Person, name): {hasattr(Person, "name")}')  # False
print(f'hasattr(Person, "NAME"): {hasattr(Person, "NAME")}')  # True
print(f'hasattr(Person, "_AGE"): {hasattr(Person, "_AGE")}')  # False
print(f'hasattr(Person, "_age"): {hasattr(Person, "_age")}')  # True
```
