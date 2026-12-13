---
title: dsh-plugin-socket
date: 2026-11-28 11:08:27
categories:
  - [tools]
  - [DSH]
tags:
  - DSH
---

# Cordis 的原理

Cordis 是插件运行时，把进程看成一棵可装卸的插件树，它只管上下文、依赖和生命周期。源码在 vendor 里，DSH 自己持有这一层，方便审计和打补丁。五个概念：

1. 插件可以是函数、类，或带 `apply` 的对象。只有别的插件要写 `ctx.某个名字` 并且 `inject` 它时，才继承 `Service`。`apply` 里向当前上下文注册能力。
2. 上下文 `ctx` 是服务容器。服务占一个稳定的键，例如 `ctx.sessions`、`ctx.llm`、`ctx.tools`。调用方按键查找，不 import 具体实现。换实现就是换挂在这个键上的插件。
3. `inject` 决定启动顺序。插件声明自己要等哪些服务先就绪然后再启动。`profile.bundles` 只决定补丁的叠放顺序，不决定谁先执行。
4. Fiber 是插件的一次运行实例。配置先用 Schemastery 校验。`ctx.effect()` 和 `ctx.on()` 登记的监听、工具、提示词片段都算副作用；卸载时按登记的反序释放。所以热重载和 `disabled: true` 都能把一个插件从树上摘掉。
5. 事件是插件之间的通信, 遵循 `namespace/action` 命名。分发方式是约定的一部分：

| 方式 | 作用 |
|---|---|
| emit | 广播，所有监听器同步执行，返回值会被忽略 |
| bail | 监听器按注册顺序运行，第一个不是 `null`、`false` 或 `undefined` 的返回值会成为最终结果 |
| serial | 监听器按注册顺序依次执行，并等待异步结果；第一个不是 `null`、`false` 或 `undefined` 的返回值会终止后续执行 |
| parallel | 全部并行，等待结束 |
| waterfall | 瀑布式事件(中间件); 每个监听器可以包装下游返回值，形成处理链。必须调用 next() 传递给下游，不调用即会短路流水线 |

## 初始化

根在 `new Context()`，源码是 `deepseek-harness/vendor/cordis/src/context.ts`。构造函数的顺序是固定的。

1. 准备两张空表。`isolate` 决定同名服务按哪个作用域找，`intercept` 决定子树里某个服务的配置要额外合并什么。
2. 造出代理 `self`，陷阱是 `ReflectService.handler`。后面四个服务和根 fiber 收到的都是 `self`，构造函数最后返回的也是 `self`。调用方拿到的 `ctx` 就是这个代理。
3. 根 fiber 的 `runtime` 是空，没有插件体，状态直接是活跃。它是整棵树的父级。
4. 用 `self` 构造四个内建服务。它们在构造里会再调用 `self` 上的方法，所以代理必须先有。
5. 清掉根 fiber 在构造过程中登记的清理函数。根重启时不会把这四个内建对象拆掉。

DSH 的 `boot()` 从这里开始：`new Context()`，设 `baseUrl`，`ctx.plugin(Loader)`，再放入这次启动才有的事实。配置文件里的行要等 Loader 的 Include 去挂。这次 web 进程放进去的名字见下文「`exec node`」。

## 四个内建服务

| 名字 | 类 | 管什么 | 混到 `ctx` 上的方法 |
|---|---|---|---|
| `reflect` | `ReflectService` | 代理取值、服务表、访问器 | `get`、`set`、`provide`、`accessor`、`mixin` |
| `registry` | `RegistryService` | 插件身份和 fiber | `plugin`、`inject` |
| `events` | `EventsService` | 上面那张事件表 | `on`、`once`、`emit`、`parallel`、`serial`、`bail`、`waterfall` |
| `logger` | `LoggerService` | 日志 | 保持 `ctx.logger`，按名字取日志器 |

`mixin` 不把方法复制成普通字段。它为每个名字登记一个访问器：读取时先取 `ctx.registry` 这类真实对象，再绑到这次调用的上下文。所以 `ctx.plugin` 和 `ctx.registry.plugin` 执行的是同一个函数。每次读 `ctx.plugin` 都会得到一个新的绑定函数，两个函数对象并不相等。

`ctx.sessions`、`ctx.webServer`、`ctx.loader` 不在这四个里。它们是插件后来 `provide` 的服务名。

## 代理如何取值

根上下文才是代理。`extend()`、`isolate()`、`intercept()` 做出来的子对象，原型链最终落到这个代理。子对象上没有的属性，读取会进同一个 `get`，第三个参数是发起读取的那个子上下文。

读 `ctx.xxx` 分三条路：

- 符号、`then`、`prototype`、数字下标、下划线开头的字段，直接读目标对象。`isolate`、`intercept` 走这里。
- 目标上真实存在的字段直接返回，例如 `registry`、`events`、`reflect`、`logger`、`fiber`。带 tracker 的对象会再包一层，方法里的 `this.ctx` 换成这次读取的上下文。
- 其余名字查 `reflect.props`。`plugin`、`provide`、`on` 是访问器。`sessions`、`webServer` 标成服务，从当前 fiber 的 `store` 往父级找；`isolate` 的标记变了就停，不再穿到父作用域。

没声明 `inject` 就读一个服务，抛的是带调用栈的 `cannot get property "…" without inject`。名字在依赖表里、但提供方还没激活，则是 `cannot get required service "…" in inactive context`。查找服务的最后一步包在 `internal/get` 这条 waterfall 里，插件可以包一层，不必改 `Context`。

## 插件如何挂上

Loader 对配置里的每一行 `import` 模块，取出导出之后调用 `ctx.registry.plugin`。插件有三种形状，身份都是解析出来的那个函数：

- 函数：箭头函数直接调用；普通 `function` 有原型，会 `new`。
- 类：`new` 出实例，再跑初始化钩子。`[Service.init]` 若返回 Promise，fiber 要等它结束才变成活跃。
- 对象：调用它的 `apply`。模块没有 `default`、但有 `apply` 时，整个模块就是插件。`export function apply` 就是这种。

`Fiber` 记下 `inject`。缺任何一个依赖，fiber 停在等待，函数体不跑。依赖后来 `provide` 并且检查通过，才先解析配置（YAML 里的 `!!js` 在这里变成值），再执行插件。`await ctx.plugin(...)` 等的就是这个 fiber。

`ctx.inject(deps, callback)` 等价于 `ctx.plugin({ inject: deps, apply: callback })`。适合等某个服务出现再做一件事，例如 `connection` 等 `webServer` 之后再登记 `/api`。配置行上的 `inject:` 和源码里的 `export const inject` 会并进同一个依赖表。

`ctx.provide(名字, 值)` 实际是 `ctx.reflect.provide`。它把这个名字标成服务，按当前 `isolate` 作用域占一个坑，记到当前 fiber 的 `store`。同作用域重复提供就抛错。fiber 已经活跃时，通知正在等这个名字的 fiber 再检查一遍。返回值是拆除函数，fiber 卸载时也会拆除：删掉记录，再通知等待者。

> 继承 `Service` 时，`super(ctx, 名字)` 内部就是这次 `provide`。方法名随意，基类不要求有 `register`。只是在已有服务上加一项（一条路由、一个工具），导出 `apply`，在里面调用那个服务自己的方法即可。

一次启动里，这两类调用是这样接上的：

1. `new Context()` 得到带四个内建服务的代理。
2. `ctx.plugin(Loader)` 没有依赖，立刻构造 Loader 并 `provide('loader')`。
3. 配置行挂上之前，`boot()` 先 `provide` 这次启动的事实，其中有 `cmdlineArgs`。
4. Include 读空的 `cordis.yml`，打上补丁，对每一行 `ctx.plugin(模块)`。
5. `web-startup` 等到 `cmdlineArgs`，`apply` 里 `provide('webStartup')`。`webserver` 因此能构造，并 `provide('webServer')`。

### 插件配置

插件配置的传入和解析遵循 从空根开始、按层叠加、整行替换 的机制, 配置树从空开始，依次应用 Bundle、Profile、Home、CLI等层的补丁，后层通过 id 寻址并覆盖前层的配置

- Bundle, 随 npm 包分发的默认配置, 通常提供插件的基础结构和默认值
- Profile, 用于定义当前运行形态(如 Web 或 headless)的特定配置, 位于 $DSH_HOME/profiles/\<name\>/cordis.patch.yml
- Home，用于定义跨多个 Profile 共享的本机偏好, 位于 $DSH_HOME/cordis.patch.yml
- CLI, 通过 --patch 参数传入, 进队本次启动生效

自定义插件配置项

```ts
import { Context, Service } from '@deepseek-ai/cordis';
import { defineTool } from '@deepseek-ai/dsh-tools';
import Schema from '@deepseek-ai/schemastery';

// 1. 定义插件元信息
export name = 'my-dsh-plugin';
export const inject = ['tools'];

// 2. 定义配置项的 ts 接口
export interface Config {
  charsPerToken: number
  defaultLanguage: 'zh' | 'es'
  verbose: boolean
}

// 3. 定义同名的 schemastery 验证器
export const Config: Schema<Config> = Schema.object({
  charsPerToken: Schema.number().default(4).description('估算每个 token 对应的字符数'),
  defaultLanguage: Schema.union(['zh', 'en']).default('zh').description('默认统计语言'),
  verbose: Schema.boolean().default(false).description('是否输出详细日志')
});

// 4. 插件入口, 接收 ctx 和经过校验的 config
export function apply(ctx: Context, config: Config) {
  ctx.logger.info(`[${name}] 插件加载成功, 当前配置:`, config);

  // 注册工具
  ctx.tools.register(defineTool({
    // ...
  }));
}

// 继承 Service 类, 定义配置项
export class MyService extends Service {
  static inject = ['tools']
  static Config: Schema<Config> = Schema.object({
    // 定义 schemastery 验证器
  })

  constructor(ctx: Context, config: Config) {
    super(ctx, 'myservice');
    const resolved = config
    // ...
  }
}
```

### ctx.provide 和 Service

- `ctx.provide(服务名, 值)` 这是一种底层的、命令式的注册方式, 可以在 apply 函数的任何位置调用, 甚至可以根据条件判断来决定是否注册。
  - 轻量，简单服务，手动调用，动态注册
  - 手动使用 ctx.effect 处理清理逻辑

```ts
import { Context } from '@deepseek-ai/cordis';

export const name = 'my-plugin';
export const inject = ['tools']; // 声明依赖

export function apply(ctx: Context) {
  // 使用 ctx.provide 注册一个服务
  ctx.provide('myService', {
    doSomething() {
      console.log('Doing something...');
    }
  });
}
```

- Service 这是一种声明式、面向对象的注册方式, 通过继承 Service 基类将服务封装成一个类, 框架会自动处理注册和生命周期。
  - 重量，有状态的复杂服务, 需要资源管理
  - 自动调用 init 和 cleanup 钩子

```ts
import { Service, Context } from '@deepseek-ai/cordis';

export default class MyService extends Service {
  // 静态声明依赖
  static inject = ['tools'];

  constructor(ctx: Context) {
    // 调用 super 自动注册服务，服务名为 'myService'
    super(ctx, 'myService');
  }

  // 生命周期：服务激活时调用
  init() {
    console.log('MyService initialized');
  }

  // 业务方法
  doSomething() {
    console.log('Doing something...');
  }

  // 生命周期：服务卸载时调用
  cleanup() {
    console.log('MyService cleaned up');
  }
}
```

# slots

- @deepseek-ai/dsh-base 提供共享模型连接、完整工具集、持久会话历史和 workspace 安全默认值的基础层
- @deepseek-ai/dsh-web-app 绑定端口，连接页面, web-startup, webserver, connection, web-runtime
- @deepseek-ai/dsh-web-frontend 是 Web 应用的入口, 在 `src/main.ts` 中 `new AppWebEntry(el).run();` 执行 `@deepseek-ai/dsh-client-web` 包的 `src/boot.ts, boot-client.ts, mount.ts`
- @deepseek-ai/dsh-client-web 组装浏览器应用, 解析加载客户端模块系统再在挂载应用之前激活每个客户端插件，挂载 UI 渲染器, `mountClient()` 调用 `uiRenderer` 服务挂载 UI
- @deepseek-ai/dsh-client-ui-renderer UI 渲染器
  - 注册 `ctx.provide('uiRenderer', { mount })` 服务，提供 `mountClient()` 的 `ctx.uiRenderer.mount()`
  - `SlotRegistry` 注册 `slots` 服务, 原型方法 `register` 实际调用的是 `SlotCore` 的 `register` 方法
    - inject 定义依赖的槽位先声明再执行回调
    - register 注册槽位和组件
    - subscribe 订阅槽位变化
    - provideRoot 注册根数据 hooks, 名称必须全局唯一
    - installScope  注册一个严格作用域的数据适配器
- @deepseek-ai/dsh-client-ui-slots `SlotCore` 普通类, 统一维护插槽和组件注册

下面用一套虚构工作台说明注册参数。外壳、页脚、工作区、通知、停靠条都不对应仓库里的插件。

## 注册的两层

插槽先被声明，再被占用。声明写在某次 `register` 的 `children` 里，记下 `kind`, `scope`, `inline`, `inject`。占用是另一次 `register`，`name` 指向已经声明的槽。同一槽名只能有一个声明者，第二条声明会失败。声明者卸掉时，它声明的子槽一起收掉。

插件先等 `slots` 服务就绪，再等目标槽被声明：

```tsx
export const inject = ['slots']

export function apply(ctx) {
  ctx.effect(() => ctx.slots.inject('slot-name', () => ctx.slots.register({ /* … */ }, Component)))
}
```

名叫 `inject` 的有三处，各等各的东西：

| 写法 | 等什么 |
|---|---|
| `export const inject = ['slots']` | Cordis 服务。`slots` 提供之后，`apply` 才执行 |
| `ctx.slots.inject('slot-name', 回调)` | 这个槽名被声明。已经声明则回调同步执行；声明收掉后效果拆除，以后再次声明会再跑 |
| 声明上的 `inject` 对象，以及登记选项里的 `inject` 函数 | 不负责等待。前者是这个槽所有占用者都收到的公共能力，后者的返回值只并进这一条组件的 props |

`slots.register` 必须是原型方法。渲染器给它套了一层可追踪代理，调用时 `this` 绑到这次调用的 fiber，卸载才能拆掉这次登记。写成箭头函数会把 `this` 固定在服务根上。

## 声明字段

运行时写进 `children` 的只有这些：

| 字段 | 作用 |
|---|---|
| `kind` | `single`、`keyed`、`list`、`chain` |
| `scope` | `root`、`session`、`session-maybe`。写在声明上，占用的 `register` 不再写一遍 |
| `inline` | 为 `true` 时锚点和错误占位用 `span`，省略时用 `div`。锚点是 `display: contents`，只提供 `[data-slot]` 地址 |
| `inject` | 一个对象。这个槽里每一条占用的组件都收到它，占用者不能换掉 |

`owner`、`keyProps`、`hookContext` 写在 `SlotMap` 的类型声明上，渲染器不读取它们。`owner` 约定每次 `renderSlot` 都要带的字段。`keyProps` 按 `key` 再加这一格自己的字段。调用时这两份合成第二个参数的一个对象；第三个参数的 `entryKey` 决定把整份对象交给哪一个组件。`hookContext` 是一次渲染自带的不透明上下文，只有槽级 `inject` 里的函数形态 hook 能看见。

`scope` 决定界面跟不跟对话走：

- `root`：全页一份。换对话，组件不拆。
- `session`：必须已经绑住一场对话。没有绑定时渲染会抛错。换对话会换一套实例。
- `session-maybe`：可以画在还没有对话的地方。会话 id 可能是 `undefined`。

声明子槽的同时，这次登记成为这些槽名唯一可以渲染它们的人。所以组件的 props 里必须有 `renderSlot`；子槽全是 `chain` 时，对应的是 `renderSlotChain`。声明了却不接这个函数，类型上过不去。框架把已经收窄到这些子槽名的函数放进 props。组件在布局需要的位置调用它，并传入这一次的 `owner`。没人登记时画出 `fallback`。这个函数可以再传给下层组件，授权身份仍是当初那次 `register`。

子槽里有 `session` 或 `session-maybe` 时，声明者还会收到 `SessionProvider`。`root` 上的组件要画这种子槽，就把 `renderSlot` 放在 `SessionProvider` 里面。已经处在一场对话里的组件沿用当前绑定，可以不再包一层。

四种 `kind`：

| kind | 一格是什么 | 一个槽名下 | 登记必须给 | `priority` | `order` | 谁被画出来 |
|---|---|---|---|---|---|---|
| `single` | 整槽一格 | 只有一格 | 无额外字段 | 这一格里的遮蔽。默认 `0`，数字小的画出来。同值再登记直接抛错 | 没有这个字段 | 优先级最低的一条 |
| `keyed` | 每个 `key` 一格 | 多格同时存在。格名是登记的 `key`，不写在 `kind` 里。一次 `renderSlot` 用 `entryKey` 只画一格，要同时看见两格就调用两次 | `key` | 同一个 `key` 里的遮蔽。默认 `0`，数字小的画出来。同值再登记直接抛错 | 没有这个字段 | 父组件这次 `entryKey` 选中的那一格里，优先级最低的一条 |
| `list` | 每个 `id` 一格 | 多格同时存在。格名是登记的 `id`。一次 `renderSlot` 把各格胜者按 `order` 排在一起 | `id` | 同一个 `id` 里的遮蔽。默认 `0`，数字小的画出来。同值再登记直接抛错 | 不同 `id` 的显示顺序，数字小的靠前，缺省按 `0`。同值再登记直接抛错 | 每个 `id` 的赢家都显示 |
| `chain` | 没有格子竞争 | 不分格 | `select` | 不做遮蔽，只决定询问顺序。数字小的先跑 `select`。相同可以并存，先登记的先问 | 没有这个字段 | 第一个返回非空的条目。全部为空时画调用方的 `fallback` |
| `hoc` | 一对(key, id) | 不分格 | `key`, `id` | 这一对内部遮蔽，越小越优先，相同则抛错 | 胜出各层的嵌套顺序, 越小越在外层 | `priority` 仍是同一格内的哲别, `order` 不排座次, 而是把已经胜出的各层套起来 |

## 占用字段

| 字段 | 作用 |
|---|---|
| `name` | 要进入的槽名 |
| `priority` | 覆盖优先级。默认 `0` |
| `key` | `keyed` 的格名 |
| `id` | `list` 的格名 |
| `order` | 只给 `list`。同优先级下的显示顺序，不决定谁盖住谁 |
| `label` | 只给 `list`。导航或页签读的名字，不进组件 props。可以是字符串或函数；函数在每次读取时再执行。读的人用 `resolveSlotLabel`，直接看存下来的字段会拿到函数本身 |
| `select` | 只给 `chain`。只根据 `owner` 返回命中值或 `null`，保持纯函数。非空返回值成为组件的 `matched` |
| `children` | 顺带声明子槽，并取得渲染权 |
| `store` | 共享句柄，或工厂。工厂在登记时调用一次，得到只属于这一条的句柄。`root` 全页一份实例；`session` 按对话再分实例 |
| `inject` | 函数，只服务这一条。参数随 `scope` 和有没有 `store` 变化：`session` 先给会话 id；有 store 再给 `actions`；`root` 又没有 store 时没有参数。返回值并进 props。业务数据从 `apply` 闭包里的 `ctx` 拿 |
| `locale` | 字典命名空间。组件因此多一个 `t`。字典用 `ctx.locale.register(命名空间, { zh, en })` 另挂；`ctx.locale.bind(命名空间)` 得到的函数在调用时读当前语言，适合放进 `label` |
| `registrant` | 诊断名。服务层会盖上调用方 fiber 的名字，一般不用手写 |

`store` 交到组件上的是 `useStore` 和 `actions`，没有实例，也没有 `set`。`useStore(s => s.字段)` 订阅快照并选出这个字段，选出的值变了才重画。`actions` 里的方法对应 `defineStore` 的写表：声明时第一个参数是草稿，框架把它绑进 `store.update`，组件只传后面的业务参数。

声明上的公共 `inject` 和登记上的 `inject()` 最后都在 props 里。两边起了同一个名字，这次登记在类型上失败。

组件上的 props 是渲染时拼出来的交叉，每一份只在对应声明存在时出现：

| 份额 | 来源 |
|---|---|
| `owner` 与当前格的 `keyProps` | 父组件这次 `renderSlot` 的第二个参数，整份展开 |
| 槽级 `inject` | 子槽声明上的公共对象 |
| 作用域套件 | `session` 带会话 id 等；`session-maybe` 在没有对话时仍可调用；再加上全局套件。`root` 没有会话套件 |
| `renderSlot`、`renderSlotChain`、`SessionProvider` | 这次登记的 `children` |
| `useStore`、`actions` | 这次登记的 `store` |
| 登记者的 `inject` 返回值 | 这一条自己的业务方法。返回值里的 `hooks` 会变成 `use某名字` |
| `matched` | 仅 `chain`，等于 `select` 的非空返回值 |
| `t` | 这次登记的 `locale` |

某一条抛错，错误边界只换掉这一格。`single`、`keyed`、`list` 会把格子让给同格的下一条；`chain` 的选择发生在挂载之前，选中之后再崩溃不会改写已经完成的选择。

### `renderSlot` 的第三个参数

调用是 `renderSlot(槽名, owner, 选项)`。第二个参数是这次交给组件的 `owner`，以及当前格的 `keyProps`，整份展开进 props。第三个参数才是这次怎么挑格子。

| 项 | 用在 | 作用 |
|---|---|---|
| `only` | `list` | 只渲染 `id` 等于这个字符串的那一格。没有匹配时画 `fallback` |
| `entryKey` | `keyed` | 只渲染 `key` 等于这个字符串的那一格。没有匹配时画 `fallback` |
| `fallback` | `single`、`keyed`、`list` | 目标格子没有登记时画的节点。没写就是空 |
| `hookContext` | 声明了需要它的槽 | 传给槽级 `inject` 里函数形态的 hook。没有声明的槽不传 |

`only` 不改变各格的 `order`，只把这一次的结果收成一格。设置左侧每一行对 `settings.section.icon` 传 `only: 该行的 id`。图标槽里 `id: 'help'` 的组件因此只出现在帮助那一行；按钮文字来自 `settings.section` 的 `label`，两边靠同一个 `id` 配对。这一格在图标槽里没有登记时，用调用处的 `fallback`。

某一格已经有登记、胜者却全部让出时，画的是错误锚点，不走 `fallback`。

链式槽不走 `renderSlot`，走 `renderSlotChain`，选项是另一套：

| 项 | 作用 |
|---|---|
| `fallback` | 全部 `select` 都返回空时画的内容 |
| `fallbackOnly` | 只画这份兜底，不跑选择器，也不解析这条链的 `scope` |
| `overlay` | 选中后把兜底藏起来（`display: none`）而不是卸掉，兜底里的状态还在。目前只有 `conversation.composer` 用 |

## 综合示例

类型约定写在 `SlotMap`。`children` 里只写运行时要记的 `kind`、`scope`、`inline`、`inject`。

```tsx
declare module '@deepseek-ai/dsh-client-ui-slots' {
  interface SlotMap {
    footer: { kind: 'single'; scope: 'root' }
    workspace: {
      kind: 'keyed' // 标识槽按 key 分格
      scope: 'root'
      owner: { area: string }
      // files、notes 不是槽名。kind 只说明这一槽按字符串分格；
      // keyProps 的键是允许的格子名，值是该格组件额外收到的 props。
      keyProps: {
        files: { fileId: string }
        notes: { noteId: string }
      }
    }
    notices: { kind: 'list'; scope: 'root' } // 标识槽按 id 分格
    dock: { kind: 'chain'; scope: 'session'; owner: { pending: unknown } }
    'files.row.badge': {
      kind: 'list'
      scope: 'root'
      inline: true
      owner: { fileId: string }
      inject: { markSeen: (fileId: string) => void }
    }
    'question.extra': { kind: 'single'; scope: 'session'; owner: { questionId: string } }
  }
}
```

`workspace` 的 `kind: 'keyed'` 只说明这一个槽按字符串分格。格子名单不在 `kind` 里，下面 `children` 的运行时记录也只有 `{ kind: 'keyed', scope: 'root' }`。`keyProps.files` 表示 `key: 'files'` 的组件多一个 `fileId`，`keyProps.notes` 表示 `key: 'notes'` 的组件多一个 `noteId`。编译器据此限制 `register` 的 `key` 和 `renderSlot` 的第二个参数。渲染器不读 `keyProps`。

`files` 和 `notes` 要等占用时写进 `register` 的 `key`，和 `name: 'workspace'` 一起放进同一条账本的 `options.key`。`renderSlot` 的 `entryKey: 'files'` 找 `options.key === 'files'` 的胜者，也就是 `FilePanel`；`entryKey: 'notes'` 用另一次比较找到 `NotesPanel`。没有名为 `files` 或 `notes` 的槽声明参与这次查找为 null。

`root` 是单格，外壳只占这一次，四个子槽在同一次 `children` 里声明。`dock` 是 `session`，所以 `Shell` 拿到 `SessionProvider`，链画在它里面。

```tsx
ctx.slots.register({
  name: 'root',
  children: {
    footer: { kind: 'single', scope: 'root' },
    workspace: { kind: 'keyed', scope: 'root' },
    notices: { kind: 'list', scope: 'root' },
    dock: { kind: 'chain', scope: 'session' },
  },
}, Shell)

function Shell({ renderSlot, renderSlotChain, SessionProvider }) {
  return (
    <>
      {renderSlot('footer', {}, { fallback: null })}
      {renderSlot('workspace', { area: 'center', fileId: 'a' }, { entryKey: 'files' })}
      {renderSlot('workspace', { area: 'center', noteId: 'n1' }, { entryKey: 'notes' })}
      {renderSlot('notices', {}, { fallback: null })}
      <SessionProvider>
        {renderSlotChain('dock', { pending: currentPending }, { fallback: null })}
      </SessionProvider>
    </>
  )
}
```

第一次 `workspace` 调用的第二个参数是 `{ area, fileId }`，`entryKey: 'files'` 把它整份交给 `FilePanel`。第二次是 `{ area, noteId }`，交给 `NotesPanel`。

### `single`

`scope` 已在声明上。状态插件带上自己的文案和自己的方法。`t` 来自 `locale`，`retry` 来自 `inject()`。

```tsx
const t = ctx.locale.bind('status')
ctx.locale.register('status', {
  zh: { offline: '网络已断开', retry: '重试' },
  en: { offline: 'Offline', retry: 'Retry' },
})

ctx.slots.register({
  name: 'footer',
  locale: 'status',
  inject: () => ({
    retry: () => ctx.reflect.get('statusApi').reload(),
  }),
}, StatusFooter)

function StatusFooter({ t, retry }) {
  return <button onClick={retry}>{t('offline')}</button>
}
```

另一条也用默认 `priority: 0` 会失败。要盖住它，给一个更小的 `priority`。

### `keyed`

keyed 插件占 `files`，并用工厂准备一份只属于自己的 store。子槽声明上的 `markSeen` 是每条标记都收到的公共方法；`SyncBadge` 自己的 `inject()` 再追加 `spin`。

```tsx
const createFileStore = () => defineStore({
  init: () => ({ names: [] as string[] }),
  actions: {
    reload: (draft) => { draft.names = loadNames() },
  },
})

ctx.slots.register({
  name: 'workspace',
  key: 'files',
  priority: 0,
  store: () => createFileStore(),
  children: {
    'files.row.badge': {
      kind: 'list',
      scope: 'root',
      inline: true,
      inject: { markSeen: (fileId: string) => files.mark(fileId) },
    },
  },
}, FilePanel)

function FilePanel({ area, fileId, useStore, actions, renderSlot }) {
  const names = useStore(s => s.names)
  return (
    <section data-area={area} data-current={fileId}>
      <button onClick={() => actions.reload()}>刷新</button>
      {names.map(name => (
        <div key={name}>
          {name}
          {renderSlot('files.row.badge', { fileId: name }, { fallback: null })}
        </div>
      ))}
    </section>
  )
}

// keyed 插件占 `notes`
ctx.slots.register({
  name: 'workspace',
  key: 'notes',
  priority: 0,
}, NotesPanel)

function NotesPanel({ area, noteId }) {
  return <p>{area}:{noteId}</p>
}
```

`area` 是槽的 `owner`，标出面板在中央区。`fileId: 'a'` 是 `files` 这一格的 `keyProps`，写在 `<section data-current>` 上。`useStore` 选出 `names`，`actions.reload()` 走 store 的写表。循环里传给标记槽的 `fileId: name` 是标记槽自己的 `owner`，每一行各传一次，不会自动等于面板上的 `'a'`。

再有人用 `key: 'files'` 且 `priority: 0` 登记，会和文件插件冲突。

```tsx
ctx.slots.register({
  name: 'files.row.badge',
  id: 'sync',
  order: 10,
  inject: () => ({ spin: () => ctx.reflect.get('sync').spin() }),
}, SyncBadge)

function SyncBadge({ fileId, markSeen, spin }) {
  return <button onClick={() => { spin(); markSeen(fileId) }}>{fileId}</button>
}
```

### `list`

`order` 只排显示顺序。`label` 是导航读的名字；组件自己的文字来自 `t`。

```tsx
ctx.slots.register({
  name: 'notices',
  id: 'network',
  order: 10,
  priority: 0,
  locale: 'status',
  label: () => t('offline'),
  inject: () => ({ retry: () => ctx.reflect.get('statusApi').reload() }),
}, OfflineBanner)

function OfflineBanner({ t, retry }) {
  return <button onClick={retry}>{t('retry')}</button>
}

ctx.slots.register({
  name: 'notices',
  id: 'trial',
  order: 20,
  priority: 0,
  label: '试用',
}, TrialBanner)

function TrialBanner() {
  return <p>试用还剩 3 天</p>
}
```

外壳的一次 `renderSlot('notices', {})` 把两条都画出来，`network` 在前。导航读名字时走账本：

```tsx
ctx.slots.entries('notices').map(entry => ({
  id: entry.options.id,
  order: entry.options.order ?? 0,
  label: resolveSlotLabel(entry.options.label),
}))
```

只画一条时写 `renderSlot('notices', {}, { only: 'trial' })`。同一 `id` 再用更小的 `priority` 才能盖住原来的横幅。

### `chain`

`select` 只看外壳传入的 `pending`。`priority` 小的先试。提问条声明了子槽，组件里调用 `renderSlot`；它已经画在外壳的 `SessionProvider` 里，子槽沿用当前对话。

```tsx
const t = ctx.locale.bind('approval')
ctx.locale.register('approval', {
  zh: { need: '待审批' },
  en: { need: 'Pending' },
})

ctx.slots.register({
  name: 'dock',
  priority: 0,
  locale: 'approval',
  select: ({ pending }) => pending instanceof Approval ? pending : null,
}, ApprovalBar)

function ApprovalBar({ matched, t, sessionId }) {
  return <p>{t('need')} {matched.title} @{sessionId}</p>
}

ctx.slots.register({
  name: 'dock',
  priority: 10,
  select: ({ pending }) => pending instanceof Question ? pending : null,
  inject: (sessionId) => ({
    answer: (text: string) => ctx.reflect.get('questions').reply(sessionId, text),
  }),
  children: {
    'question.extra': { kind: 'single', scope: 'session' },
  },
}, QuestionBar)

function QuestionBar({ matched, answer, renderSlot }) {
  return (
    <form>
      <p>{matched.text}</p>
      {renderSlot('question.extra', { questionId: matched.id }, { fallback: null })}
      <button type="button" onClick={() => answer(matched.text)}>回复</button>
    </form>
  )
}
```

`ApprovalBar` 的 `matched` 是那条审批，`t` 来自 `locale`，`sessionId` 来自会话套件。`QuestionBar` 的 `answer` 由 `inject(sessionId)` 返回；`sessionId` 是工厂参数，组件直接调用 `answer`。当前是审批时提问条不会挂上。两条 `select` 都返回空时，外壳给出的 `fallback` 被画出来。

## 框架提供的 hooks

这些 hook 是各 adapter 加进组件的标准 props。按目标槽的 `scope` 出现，跟组件来自哪个包无关。类型写在 `GlobalStandardProps`、`SessionStandardProps`、`SessionMaybeStandardProps` 的声明合并里。`ui-slots` 里这三个接口一开始是空的，拥有数据的包再合并进具体成员。

包里没有 `function useSessions` 这种定义。包交出的是一份可观察源，键用短名字，例如 `sessions`。渲染器在画组件时把它绑成 `useSessions`，再展开到 props 上。

### 按 scope 能拿到什么

所有 scope 都有，来自根绑定：

| 组件上的名字 | 登记的源名字 | 提供方 | 源 |
|---|---|---|---|
| `useSessions` | `sessions` | `ui-session` | `ctx.sessions.list` |
| `useSessionStatus` | `sessionStatus` | `ui-session` | `UiSession.sessionStatus` |
| `useSessionRetainInfo` | `sessionRetainInfo` | `ui-session` | `ctx.sessions.retainInfo(key)` |
| `useSessionAccess` | `sessionAccess` | `ui-session` | `remoteAccess.source('session', id, action)` |
| `useWorkspaces` | `workspaces` | `ui-workspace` | `workspaces.list` |
| `useWorkspaceAccess` | `workspaceAccess` | `ui-workspace` | `remoteAccess.source('workspace', id, action)` |
| `usePanelInfo` | `panelInfo` | `ui-layout` | 布局 store 的 `panelInfo` |

文档 `slots.zh.md` 还列了 `useRemoteAccess`，归在 `api-remote-access`。当前源码树里没有这个包，也没有名为 `remoteAccess` 的根贡献。现有的全局权限 hook 是 `useSessionAccess` 和 `useWorkspaceAccess`。

只有绑了对话才有，来自绑定对话：

| 组件上的名字 | 登记的源名字 | 提供方 |
|---|---|---|
| `useSession` | `session` | `ui-session` 内建 |
| `useProjection` | `projection` | `ui-session` 内建 |
| `sessionId` | `sessionId` | `ui-session` 内建。这是普通值，名字不改 |
| `useAccess` | `access` | `ui-session` |
| `useConversation` | `conversation` | `ui-conversation` |
| `useInput` | `input` | `ui-conversation` |
| `inputActions` | `inputActions` | `ui-conversation`。这也是普通值 |
| `useChat` | `chat` | `ui-chat` |
| `useTrajectory` | `trajectory` | `ui-trajectory` |

`session` 槽拿到确定的源，缺源会在组装时抛错。`session-maybe` 使用同一份名单里的前两行所属的那几项：没有对话时 hook 仍在，选出的结果可以是空。`useChat` 和 `useTrajectory` 只登记了严格 `session` 的类型。

`useStore` 由这条登记的 `store` 推导，`t` 由这条登记的 `locale` 推导。它们是注册项自己的 props，不在上面两张表里。

### 短名字怎么变成组件上的 hook

`provideRoot` 交出去的不是组件方法，返回值只是拆除函数。`hooks`、`keyedHooks` 的键一直是短名字；值是带 `getSnapshot` 和 `subscribe` 的源，或者一个按 key 返回这种源的函数。组件里的 `useSessions` 是画这一条登记时造出来的函数，放进 props。组件从 props 里解构出来，**在渲染期间调用**。包里没有 `function useSessions`。

**1. 登记，键保持短名字。** `ctx.slots.provideRoot` 把这次贡献推进名单，`rebuildRootBinding` 合成一份根绑定 `{ hooks, keyedHooks, props }`。写进表的键仍是 `sessions`。查重时先用 `standardHookPropName` 预算组件上的名字：首字母大写，前面加 `use`。`hooks.sessions`、`keyedHooks.sessions`、`props.useSessions` 都会落到 `useSessions`，三者只能有一个。查重通过后，表里保存的仍是短名字。
`props` 格不改名，普通值要自己写成最终名字，所以 `sessionId` 登记成 `props.sessionId`，组件上仍叫 `sessionId`。

```tsx
ctx.slots.provideRoot({
  hooks: {
    sessions: ctx.sessions.list,
    sessionStatus: service.sessionStatus,
  },
  keyedHooks: {
    sessionRetainInfo: key => ctx.sessions.retainInfo(key),
    sessionAccess: (sessionId, action) => action === undefined
      ? undefined
      : ctx.remoteAccess.source('session', sessionId, action),
  },
})
```

登记挂在调用方 fiber 上。插件卸掉时从名单拿掉这次贡献，再发布一整份新绑定。

**2. 发布给渲染树。** `RootStandardProvider` 订阅这份根绑定。绑定对象换了，下面的标准 props 按新对象重新生成。同一份源上绑出来的函数身份不变。

**3. 画组件时改名，并包成 hook。** `standardKit` 调用 `materializeStandardBinding`。对 `hooks` 的每一项，`sessions` 写成 `useSessions`，再用 `observableHook` 包住源。`observableHook` 对同一个源对象只调用一次 `bindSnapshotSelector`。那个函数内部是 `useSyncExternalStoreWithSelector`，订阅源的 `subscribe`，用 `getSnapshot` 取当前值。
所以它必须在组件渲染期间调用，调用顺序要稳定，和 React 自己的 hook 受同一套约束。它不是从模块 import 来的。

对 `keyedHooks` 的每一项同样改名，包成 `keyedObservableHook`。调用时先按参数找到一份源，再交给同一种选择器。

**4. 作为 props 展开。** `renderEntry` 渲染的是 `<Comp {...kit} {...injected} {...slotInjected.props} {...ownerProps} />`。`kit` 里已经有 `useSessions`。组件参数就是这份 props，解构之后调用：

```tsx
function SessionRow({ useSessions }: { useSessions: (select: (state: SessionListState) => unknown) => unknown }) {
  const items = useSessions(state => state.items)
  // …
}
```

`useStore` 和 `t` 不走这张短名字表。有 store 声明时，渲染器把实例本身绑成 `useStore`；有 `locale` 声明时，写成 `t`。上面「按 scope 能拿到什么」里这两项因此单列。

登记项自己的 `inject()`，以及槽级公共 `inject` 里的 `hooks` / `keyedHooks`，用同一次改名和绑定，结果和 `kit` 一起展开。那是这一条登记或这一个槽自己的源，不进根绑定。

### 根绑定和会话绑定

源不随当前对话更换时，用 `ctx.slots.provideRoot`。贡献进入根绑定，任何 scope 的组件都先摊上这份。上一节的 `sessions`、`sessionStatus` 就是这样：源在登记时就确定。

源和当前对话绑定时，用 `ctx.uiSession.provide`。它只登记名字和解析函数。某场对话被物化时，`resolve(binding)` 才交出那一份源。换对话就换绑定。`useChat`、`useConversation`、`useInput`、`inputActions`、`useTrajectory` 走这里。`useSession`、`useProjection`、`sessionId` 写在 `ui-session` 的内建描述里，同一条物化路径，不经过 `provideRoot`。

```tsx
ctx.uiSession.provide({
  hooks: ['trajectory'],
  resolve: binding => ({ hooks: { trajectory: trajectorySource(binding) } }),
})
```

`session-maybe` 没有对话时，名单里的名字仍在，源是 `undefined`。hook 函数仍传给组件，选出的结果可以是空。

两条路径在画组件时汇合。`standardProps` 对根绑定和这场对话的绑定各调用一次 `materializeStandardBinding`，先铺根上的 `use*`，再铺这场对话的。会话组件里，根上的 keyed hook 因此拿到默认 key，就是当前会话 id。只画根 scope 的组件时没有这个默认 key。

### `hooks` 和 `keyedHooks`

两格是登记时的并列输入，都要等到第 3 步才变成 `use*`。可以只登记其中一格。短名字各自只能登记一次。

`hooks` 的值是一份已经确定的源。全页或这一场对话只有这一份快照。`useWorkspaces(state => state.items)` 从 `workspaces.list` 里取字段。要看哪一场会话，在选择器里写 `state.byId[id]`，不会因此换成另一份源。

`keyedHooks` 的值是函数 `(key, member?) => 源 | undefined`。它不读取旁边那份 `hooks` 快照。`workspaceAccess` 按工作区 id 和动作去取允许状态，和 `workspaces.list` 没有读取关系。一个名字下面只有这一个函数；不同参数各返回自己的源。再要按另一种方式取数据，就再登记另一个名字，例如 `sessionRetainInfo`。

画成 hook 之后有三种调用：

- `useWorkspaceAccess(workspaceId, action)`：两个字符串。第二个是 member，按 `(key, member)` 取源，返回整份快照。
- `useWorkspaceAccess(workspaceId, selector)`：第一个是 key，第二个从那份源里选字段。
- `useWorkspaceAccess(selector)`：第一个参数不是字符串时，用第 3 步带入的默认 key。会话组件里，根绑定上的 keyed hook 默认 key 是当前会话 id。工作区权限没有这个默认对象，调用时要自己传入 `workspaceId`。

# 服务对照

这一章成对记录职责相邻的 Remote 服务。每对单独成一节：先写共用约定，再分别写各自的方法，最后写边界和不能互相替代的部分。后文按同一结构追加。

## host 包

是 DSH 的宿主侧大脑，它不直接参与 Agent 的业务逻辑，而是专注于协议定义、API路由、宿主能力提供和前后端通信, 它让浏览器里看到的一切交互，都能安全、高效地映射到 Nodejs 宿主环境中执行

- API 网关和协议代理, 作为所有客户端共享的API网关，它定义了前后端通信的协议约定，并提供宿主侧的实现
- 宿主能力承载, 提供 Web 服务器、前端静态资源托管、目录选择器等基础宿主能力
- 插件协作枢纽, 通过 ctx 上的服务于其它插件协作，而不是直接 import

| 包 | 职责 |
|---|---|
| `apiProxy` | 共享宿主 API 网关和协议约定 (ctx.apiProxy) |
| `webserver` | HTTP 路由载体 node:http (ctx.webServer) |
| `frontend-static` | 占据回退席位的 SPA dist 服务器 |
| `directory-picker` | 目录选择 seam (Service Definition) |
| `directory-picker-native` | 原生 OS 目录选择器后端 |
| `directory-picker-browse` | 应用内目录浏览器后端 |
| `directory-picker-auto` | 宿主自适应选择器组合 |
| `plugin-inventory` | Loader 插件状态的只读投影 |

## session 包

由 ctx.sessions 提供核心服务

### 轮次结构

turn/start -> user/message -> step/start -> assistant-stream/chunk* -> tool/call -> tool/result -> assistant/message -> step/end -> turn/end

## WorkspaceFiles 与 WorkspaceWrite

`WorkspaceFiles` 是框架的只读文件服务，命名空间 `workspaceFiles`，包是 `@deepseek-ai/dsh-api-workspace-files`。`WorkspaceWrite` 是写服务，命名空间 `workspaceWrite`，由插件 `tmates-workspace-write` 提供，只有宿主端。两者共用同一次会话根解析，方法不重叠：前者读内容和观察变更，后者改文件，并带一份带修改时间的目录列表。

### 共用的会话根

两个服务的 Remote 方法，第一个参数都必须叫 `workspaceFileScope`。Gateway 按参数名匹配 lookup。这个 lookup 只由 `WorkspaceFiles` 注册一次，名字是 `workspaceFileScope`，线上字段是 `workspaceFileScopeId`，资源类型是 session。`WorkspaceWrite` 再注册同名 lookup 会让派发报错。

解析不加载会话事件，也不启动 Agent。会话还活着就用内存里的 header，否则读已落盘的会话头。`workspaceRoot` 取 header 的 `cwd`；header 没有 cwd 时，用部署的沙箱策略工作区根。相对路径按这个根解析。

`WorkspaceFiles` 的依赖是 `fs`、`sandboxPolicy`、`sessions`、`typert`。`WorkspaceWrite` 只依赖 `fs`，自己不持有会话表。

### WorkspaceFiles

类注释写明这个服务不提供修改。读文件把内容经 Remote 送出，和把路径交给本机打开器不是同一层暴露。

| 方法 | 作用 | 路径边界 |
|---|---|---|
| `read` | 从 UTF-8 文本里按行切一页。`streamText` 解码，读到页后的第一个字符就停，不把整个文件放进内存 | 工作区外的普通文件也允许读。相对路径的基准是会话根，这个根不是读围栏 |
| `readBytes` | 整文件，或一个字节窗，不按文本解码。可用 `baseFile` 把相对路径收在另一个文件所在目录 | 同上 |
| `stat` | 只回绝对路径、版本号、字节数 | 同上 |
| `list` | 列一层直接子项：名字、类型、大小。符号链接目录先解析，解析结果必须仍是目录且仍在工作区内 | 必须落在该会话工作区里 |
| `changes` | 流式订阅一个文件，或一层目录的直接条目。先发 `ready`，再发失效后的当前元数据 | 文件按读权限，可以在工作区外；目录仍限制在工作区内 |

读文件前先 `lstat` 看路径本身，不跟随最后一段。不是普通文件就拒绝。页内出现 NUL，或后端判定不是 UTF-8，错误码是 `workspace-file/not-text`。

默认上限写在配置里，超出是拒绝，不会把一页悄悄截短：

| 配置 | 默认 | 管什么 |
|---|---|---|
| `maxBytes` | 2MB | 一页文本，以及一个字节窗 |
| `maxFileBytes` | 32MB | 一次整文件 `readBytes`。文件本身没有总大小上限，调用方可以分页 |
| `maxLines` | 5000 | 一页最多多少行。请求更大直接拒绝 |
| `maxEntries` | 2000 | 一次 `list` 最多返回多少项，其余丢弃并标 `truncated` |

失败码在 `workspace-file/` 下，例如 `not-found`、`not-text`、`not-regular-file`、`not-directory`、`too-large`、`outside-workspace`。

### WorkspaceWrite

官方文件系统抽象没有 mkdir、rename、delete。这个服务补上写、建目录、改名或移动、同目录复制、回收站，以及一份带修改时间的列目录。`writeText` 走 `ctx.fs.writeText`，并带上 `{ mode: 'workspace-write', workspaceRoot }`，使这次调用的可写根和目标所在的围栏根一致。其余改动对 `ctx.fs.processPath` 使用 `node:fs`，只在本地文件系统后端上成立；远程或沙箱文件系统后端不能走这条路径。

| 方法 | 作用 | 落点 |
|---|---|---|
| `writeText` | 整文件覆盖或新建。可选带上 `stat` 返回的 version；版本不符是 `conflict` | |
| `writeBytes` | 按 base64 写入。先写同目录临时文件再改名，读者不会看到半截内容 | |
| `mkdir` | 建一层目录。已存在，或父目录不存在，则拒绝 | |
| `rename` | 改名或移动，名称由调用方放进目标路径。不能搬进自身或子目录，不能跨磁盘，目标已存在则拒绝。目标父目录不存在时另行说明 | |
| `backup` | 在同目录复制一份。文件 `note.md` 得到 `note.backup.md`，目录和无扩展名得到 `name.backup`，重名则 `name.backup-2`。不跟随符号链接。配额或磁盘剩余不够则拒绝 | |
| `trash` | 把条目改名进 `.tmates-trash/<trashName>`，并写同名 `.json` 旁车：原名、原绝对路径、删除时间、类型、普通文件的字节数。`trashName` 是 base36 时间戳加随机后缀 | 只由这次调用的会话工作区决定：`<workspaceRoot>/.tmates-trash/`。`workspaceRoot` 是会话头的 `cwd`，没有则用沙箱工作区根。不看被删条目在哪一层，也不看它落在哪个并列目录。会话工作区是 A 时，删除 B 中任意一层仍进入 A 的回收站；反过来相同。不能删除会话工作区根本身。条目与该工作区不在同一块盘时，`rename` 失败 |
| `restore` | 按旁车里的原路径改回去。原位置已有条目，或原路径越出围栏，则拒绝。父目录缺失时按原路径逐级创建 | 从上面那个目录取出。旁车里的原绝对路径决定回到哪里 |
| `deletePermanent` | 删掉回收站里的本体和旁车 | 同一目录 |
| `listTrash` | 列出回收站，新的在前。目录不存在时为空列表 | 同一目录 |
| `listDetailed` | 列一层，带大小和 mtime。名为 `.tmates-trash` 的项不返回，同层指向同一真身的别名软链也不返回 | |
| `usageStats` | 步行统计已用字节、配额和体积最大的文件。步行时跳过 `.tmates-trash`、`.git`、`node_modules`、`__pycache__` | |

单文件写入上限 50MB。`writeText` 按 UTF-8 字节数，`writeBytes` 按解码后的长度。

每一条路径都先 `resolve`（对已存在的目标取 realpath），再用 `contains` 收进围栏。允许的根有三处，命中哪一处，这次 `writeText` 的沙箱策略就用哪一处：

1. 浏览根：`CLAW_HOME` 可读则用它，否则 `DSH_FILES_ROOT`，都没有则用用户主目录。
2. 当前会话的 `workspaceRoot`。
3. `DSH_LEGACY_WS_ROOT` 指向的目录存在时，作为迁移根。

`..`、绝对路径越界、以及解析后落到围栏外的符号链接，都是 `workspace-write/outside-workspace`。任一围栏根下的 `.tmates-trash` 对 `writeText`、`writeBytes`、`mkdir`、`rename`、`trash` 都是禁区。回收站里的条目只能经 `restore`、`deletePermanent`、`listTrash`。`trashName` 必须是单段文件名，不能是 `.`、`..`，不能含斜杠，也不能以 `.json` 结尾。

失败码在 `workspace-write/` 下：`outside-workspace`、`not-found`、`conflict`、`too-large`、`quota`、`bad-trash-entry`。

### 区别

| | WorkspaceFiles | WorkspaceWrite |
|---|---|---|
| 命名空间 | `workspaceFiles` | `workspaceWrite` |
| 提供方 | 框架包 `@deepseek-ai/dsh-api-workspace-files` | 插件 `tmates-workspace-write` |
| 方向 | 读、列目录、订阅变更 | 写、移动、复制、回收站；另有带 mtime 的列目录和用量统计 |
| 会话根 | 注册 `workspaceFileScope` | 复用同一个 lookup，不重复注册 |
| 读文件 | 不限制在工作区内 | 没有对应的内容读取方法 |
| 列目录 | `list` 锁在会话工作区，无 mtime，一层最多 2000 项 | `listDetailed` 走上面的三处围栏，带 mtime，并隐藏回收站目录名 |
| 订阅 | `changes` 流 | 无 |
| 改文件 | 无 | 有。除 `writeText` 外直接使用本地 `node:fs` |
| 回收站 | 无 | 当前会话 `workspaceRoot` 下的 `.tmates-trash/`，本体加旁车。落点不随被删条目的目录改变 |
| 失败码前缀 | `workspace-file/` | `workspace-write/` |

两边不能互换。分页文本、字节窗、文件版本和变更流只在 `workspaceFiles`。建目录、改名、复制、回收站和乐观锁写入只在 `workspaceWrite`。`list` 与 `listDetailed` 都是列一层，约束不同：前者锁会话工作区并有条数上限，后者锁三处写围栏并带上修改时间。

# Socket 流处理说明

本文汇总浏览器与宿主之间的 WebSocket 分发、一次提问的生命周期，以及 `turn` / `step` 的计数规则。下面按一条已完成的提问来写：浏览器连上 `WebSocket /api/remote.mux`，在一场对话里提交一句话，模型正常结束。

代码位置：

- 复用与分发：`deepseek-harness/packages/api/gateway/src/client/stream-client.ts`、`stream-server.ts`
- 会话跟随：`deepseek-harness/packages/api/session-controller/src/history.ts`、`client/transport.ts`
- 提问与循环：`deepseek-harness/packages/api/session-controller/src/commands.ts`、`deepseek-harness/packages/core/agent-loop/src/agent.ts`
- 模型帧翻译：`deepseek-harness/packages/llm/llm-pi-ai/src/stream.ts`
- 轮次投影：`deepseek-harness/packages/core/agent-loop/src/index.ts` 的 `turnBoundary`

## 1. 两条通道

提问和回答不走同一个 HTTP 响应。

| 通道 | 地址 | 作用 |
|---|---|---|
| 一元 RPC | `POST /api/<endpoint>` | 提交问题、建会话、读一页历史。`POST /api/session/prompt` 的响应只有 `{ accepted: true }` |
| 复用流 | `WebSocket /api/remote.mux` | 一条物理连接上的多条逻辑流。模型正文从这里逐帧推下 |

物理帧都是文本 JSON。浏览器发出 `open` / `item` / `end` / `cancel`，服务器回 `item` / `end` / `error`。页面建连时对五条逻辑流各发一个 `open`。正常完成且这些流一直开着读时，服务器回的是 `item`。

## 2. 时序图

- **多对话**。一条 socket 上可以同时打开多场对话。每场对话自己 `open` 一条 `session/follow`（以及自己的 `job/list`）。`workspace/follow`、`$events`、`session/control` 仍然各一条，不按对话拆开。

```mermaid
sequenceDiagram
    autonumber
    participant UI as 浏览器
    participant HTTP as POST session/prompt
    participant Mux as remote.mux

    Note over UI,Mux: 物理连接仍是一条。workspace/follow、$events、session/control 在建连时各 open 一次，对话变多也不会再 open。

    UI->>Mux: open session/follow，address 指向对话 A
    Note over Mux: 分配这一路自己的 streamId。此后只把对话 A 的日志和模型流推进这一路。
    Mux-->>UI: snapshot

    UI->>Mux: open job/list，带对话 A 的 sessionId
    Mux-->>UI: rows

    UI->>Mux: open session/follow，address 指向对话 B
    Note over Mux: 再分配另一个 streamId。两场对话是两行收件箱，互不覆盖。
    Mux-->>UI: snapshot

    UI->>Mux: open job/list，带对话 B 的 sessionId
    Mux-->>UI: rows

    par 多场对话可以交错提交
        UI->>HTTP: prompt，目标是对话 A
        HTTP-->>UI: accepted
        Mux-->>UI: 对话 A 的 event 与 assistant-stream，帧上是对话 A 的 streamId
        Mux-->>UI: session/control 的 projection，帧内 sessionId 指向对话 A
        Mux-->>UI: $events 的 api-session/status，参数里的 sessionId 指向对话 A
    and
        UI->>HTTP: prompt，目标是对话 B
        HTTP-->>UI: accepted
        Mux-->>UI: 对话 B 的 event 与 assistant-stream，帧上是对话 B 的 streamId
        Mux-->>UI: session/control 与 $events 的帧，sessionId 指向对话 B
    end

    Note over UI: follow 上的帧经常不带 sessionId。浏览器只按 streamId 送回打开它的那一场。共享流不靠 streamId 区分对话，看帧里的 sessionId 或 workspaceId。
```

- 一轮提问从建连到收尾

模型若要调工具，`finish` 为 `tool-calls`。当前 `step` 写 `tool/call` 与 `tool/result` 后，`turn` 不变，再进入下一个 `step`。同一步里的失败重试不加 `step`。

```mermaid
sequenceDiagram
    autonumber
    participant UI as 浏览器
    participant HTTP as POST session/prompt
    participant Agent as Agent
    participant Log as 会话日志
    participant Mux as remote.mux

    Note over UI,Mux: 阶段一 建连

    Note over UI,Mux: 一条 socket 上开五条逻辑流。每条 open 生成自己的 streamId，两端记入 streamId 到收件箱的表。此后每帧只带 streamId，查表送回打开它的那一路。查不到就丢弃。所以 follow 上的 text-delta 可以不带 sessionId。

    UI->>Mux: open workspace/follow，参数空
    Mux-->>UI: baseline
    Note over Mux: 工作区全表。这条流不绑某一场对话。每条记录自带 workspaceId 和 sessionIds。之后的变化是 upsert、remove、order、archived、pinned。

    UI->>Mux: open $events，参数空
    Mux-->>UI: ready
    Note over Mux: ready.clientId 标识这一次浏览器连接，用来对上稍后的 HTTP 回执，不是会话号。整页只此一条。会话是否在跑靠后面的 emit 参数。

    UI->>Mux: open session/control，参数空
    Mux-->>UI: baseline
    Note over Mux: 所有会话的投影初值，每套带 sessionId。之后只推变过的键，帧上仍有 sessionId。

    UI->>Mux: open session/follow
    Note over UI,Mux: open 的 address.sessionId 绑住这一场对话。服务端只把该会话的日志和模型流推进这个 streamId。多场对话的拆法见上方。
    Mux-->>UI: snapshot
    Note over Mux: 打开时的历史窗口。刷新后的旧气泡来自这里，不来自即将开始的 delta。

    UI->>Mux: open job/list，带该 sessionId
    Mux-->>UI: rows
    Note over Mux: 该会话可见的后台任务。有任务时数组非空。盯某一条输出要另开 job/follow。

    Note over UI,Mux: 阶段二 提交。本地先画一句，HTTP 只负责把这句话交进队列。响应里没有模型正文。

    UI->>UI: beginSubmission，先画出用户这句话
    UI->>HTTP: mode = queue
    HTTP->>Agent: followup，放入 next-turn 并唤醒
    Agent->>Log: agent/inbox/spliced
    Log-->>Mux: event，走这场对话的 follow
    Note over Mux: 排队，还不是用户气泡。control 同时推 projection key=inbox。
    Agent->>Log: turn/start
    Note over Agent: turn 是一轮用户提问。空会话 lastTurn 为 0，第一句是 turn 1。新建对话本身不写 turn/start。之后每轮在上次的 lastTurn 上加 1。step 从 0 起。
    Agent->>Log: agent/inbox/spliced
    Note over Agent: 从 next-turn 取走这句，交给即将开始的 step。
    Mux-->>UI: api-session/status true，走 $events
    Note over Mux: 输入区显示正在跑。整轮结束后再推 false。activity 是时间戳，只刷新最近活跃。
    HTTP-->>UI: accepted true

    Note over UI,Mux: 阶段三 这一轮的第一次模型调用。step 是 turn 里面的一次 llm.stream 或 工具调用。没有工具调用时这一轮只有一步。

    Agent->>Log: step/start
    Agent->>Log: user/message
    Log-->>Mux: event
    Note over UI: 正式用户句。浏览器用它换掉阶段二的本地回显。气泡以这条为准。

    Agent->>Mux: assistant-stream start
    Note over Mux: 声明这一次模型尝试。attemptId 以会话 id 加次数组成。chunk 不写日志。

    Agent->>Mux: block-start reasoning，然后若干 reasoning-delta
    Note over Mux: 推理开始并逐段推送。此时还没有 block-end。

    Agent->>Mux: block-start text，然后若干 text-delta
    Note over Mux: 正文开始。切块的信号是这个 block-start，不是 block-end。浏览器把 delta 收成 live-chunk，按帧把字画出来。

    Agent->>Mux: block-end reasoning，再 block-end text
    Note over Mux: 整段流收尾才发，而且先推理后正文。各带该块全文，用来封存。页面逐字显示不靠这两帧。

    Agent->>Mux: usage
    Note over Mux: 单独一帧。这一次调用的 token，给侧栏，不画进气泡。正式消息里会再存一份。

    Agent->>Mux: finish，reason.kind = stop
    Note over Mux: 紧跟 usage 的下一帧。表示模型为何停下。stop 表示正常说完。若是 tool-calls，turn 不变，执行工具后再 step+1。

    Note over UI,Mux: 阶段四 收成日志并结束这一轮。三个词各管一层。

    Agent->>Log: assistant/message
    Note over Log: 落盘的正式回复：全文、usage、模型名。刷新后靠它恢复。
    Agent->>Mux: end，committed，指向这条 assistant/message
    Note over Mux: 只表示这段流已经写成刚才那条日志。浏览器这时才放出先前压住的正式消息。abandoned 表示没能落盘。
    Agent->>Log: step/end
    Note over UI: 这一次模型调用结束。浏览器撤掉临时 live-chunk，气泡改由这条 assistant/message 支撑。
    Agent->>Log: turn/end，completed
    Note over Agent: 整轮提问结束。completed 表示没有待执行工具，也没有报错。它和 committed 不是一回事。
```

`queue` 调用 `followup`，把消息放进下一轮并唤醒循环。`steer` 则放进 `next-step`，可以插进当前轮的下一步，而不是新开一轮。

同一 `step()` 里如果请求失败并重试，`step` 不加。一轮结束后若队列里还有下一条用户消息，不回到 idle，`step` 清 0，再 `turn + 1`。重新打开同一条会话时，投影把历史里的 `turn/start` 重放一遍，得到同一个 `lastTurn`。

`block-end` 排在最后一个 `text-delta` 之后，是因为 pi-ai 把 `thinking_end` / `text_end` 留到整段回答结束才发，适配层一对一转发：

```ts
// llm-pi-ai/src/stream.ts
thinking_start → block-start reasoning
thinking_delta → reasoning-delta
text_start     → block-start text
text_delta     → text-delta
thinking_end   → block-end reasoning   // 带上 event.content 全文
text_end       → block-end text
done           → usage            // 单独一帧
               → finish           // 下一帧
```

打开 follow 时会话只绑定一次：

```ts
// client/transport.ts
this.remote.session.follow({
  address: this.address,
  assistantStream: true,
})
```

## 3. 收尾词

这些帧都在 WebSocket 的 `{ type: "item", streamId, value }` 里，按这次抓包在 `session/follow` 上的到达顺序排列:

- 打开时第一帧的 `value.type` 是 `snapshot`。
- 日志帧 `value` 是 `{ type: "event", event }`。
- 模型帧 `value` 是 `{ type: "assistant-stream", frame }`。chunk 行的结构都写到完整的 `frame`，与 `block-start` 对齐。字段名与抓包一致，不填某一次的序号或正文。

| 帧 | 出现位置 | 作用 | 结构 |
|---|---|---|---|
| `snapshot` | `session/follow` 打开后的第一帧 | 打开时的历史窗口。刷新后的旧气泡来自 `records`，不来自即将开始的 delta | `value: { type: "snapshot", header: { version, id, createdAt, cwd, isSeeded, agentPreset }, cursor, records, hasMore, projections: { asOfSeq, values }, assistantStream: { revision } }` |
| `agent/inbox/spliced` | type 为 `event` 日志帧 | 用户这句话先入队，还不是气泡。`inserted` 里是待发送的用户句 | `event: { type: "agent/inbox/spliced", seq, time, data: { target, start, inserted: [{ role, id, content, source }] } }` |
| `turn/start` | 同上 | 一轮用户提问开始。载荷是 `{ turn }`。空会话从 1 起。新建对话本身不写这一帧，之后每轮在上次的轮次上加 1 | `event: { type: "turn/start", seq, time, data: { turn } }` |
| `agent/inbox/spliced` | 同上 | 从队列取走这句，交给即将开始的 step。`inserted` 为空，`removedCount` 是取走的条数 | `event: { type: "agent/inbox/spliced", seq, time, data: { target, start, removedCount, inserted: [] } }` |
| `step/start` | 同上 | 这一轮里的一次模型调用开始。载荷是 `{ turn, step }`。`step` 从 1 起。同一步里的失败重试不加 `step`。没有工具调用时这一轮只有这一次 | `event: { type: "step/start", seq, time, data: { turn, step } }` |
| `user/message` | 同上 | 正式用户句。浏览器用它换掉提交时的本地回显。气泡以这条为准 | `event: { type: "user/message", seq, time, surfaceOp, data: { role, id, content, source } }` |
| `assistant-stream` / `start` | type 为 `assistant-stream` 的 frame | 声明这一次模型尝试。`attemptId` 以会话 id 加次数组成。chunk 不写日志 | `frame: { type: "start", attemptId, revision, turn, step, startedAfterSeq }` |
| `block-start` / `reasoning` | 同上 | 推理块开始 | `frame: { type: "chunk", attemptId, revision, index, time, chunk: { type: "block-start", index, blockType: "reasoning" } }` |
| `reasoning-delta` | 同上 | 推理的一段。此时还没有 `block-end` | `frame: { type: "chunk", attemptId, revision, index, time, chunk: { type: "reasoning-delta", index, text } }` |
| `block-start` / `text` | 同上 | 正文块开始。切块的信号是这个 `block-start`，不是 `block-end` | `frame: { type: "chunk", attemptId, revision, index, time, chunk: { type: "block-start", index, blockType: "text" } }` |
| `text-delta` | 同上 | 正文的一段。浏览器收成 `live-chunk`，按帧把字画出来 | `frame: { type: "chunk", attemptId, revision, index, time, chunk: { type: "text-delta", index, text } }` |
| `block-end` / `reasoning` | 同上，排在最后一个 `text-delta` 之后 | 封存完整推理。页面逐字显示不靠这帧 | `frame: { type: "chunk", attemptId, revision, index, time, chunk: { type: "block-end", index, block: { type: "reasoning", text } } }` |
| `block-end` / `text` | 同上 | 封存完整正文 | `frame: { type: "chunk", attemptId, revision, index, time, chunk: { type: "block-end", index, block: { type: "text", text } } }` |
| `usage` | 同上 | 这一次模型调用的 token，给侧栏用量。正式消息里会再存一份 | `frame: { type: "chunk", attemptId, revision, index, time, chunk: { type: "usage", usage: { inputTokens, outputTokens, totalTokens } } }` |
| `finish` | 同上 | 模型为什么停下。`stop` 是正常说完；`tool/call` 还要执行工具并进入下一步；`max-tokens` / `error` 按截断或失败处理 | `frame: { type: "chunk", attemptId, revision, index, time, chunk: { type: "finish", reason: { kind }, replayState: { response, blocks } } }` |
| `assistant/message` | type 为 `event` 日志帧 | 落盘的正式回复：完整推理和正文、usage、模型名。刷新后靠它恢复 | `event: { type: "assistant/message", seq, time, surfaceOp, data: { turn, step, message, usage, stream } }` |
| `committed` | type 为 `assistant-stream` 的 frame, `end.outcome` | 这段流已经写成某一条 `assistant/message`。只表示流和日志对上了 | `frame: { type: "end", attemptId, revision, index, outcome: { kind: "committed", eventType: "assistant/message", seq } }` |
| `abandoned` | 同上, `end.outcome` | 流开了头，但没能落成日志 | `outcome: { kind: "abandoned" }`。没有 `eventType` 和 `seq`。这次抓包没有这一帧 |
| `assistant/attempt` | 同上, `end.outcome.eventType` 的另一种 | 失败或中断、没有正式回复时的落盘类型。正常完成时是 `assistant/message` | `outcome.eventType: "assistant/attempt"`。对应日志 `data: { turn, step, stream }`，没有 `message` |
| `step/end` | type 为 `event` 日志帧 | 这一次模型调用结束，浏览器撤掉临时字 | `event: { type: "step/end", seq, time, data: { turn, step } }` |
| `turn/end` | 同上 | 整轮用户提问结束 | `event: { type: "turn/end", seq, time, data: { turn, reason: { kind } } }` |
| `completed` | 同上, `turn/end.reason.kind` | 这轮正常收工：没有待执行工具，也没有报错 | 不是单独一帧。`turn/end` 的 `data.reason` 为 `{ kind: "completed" }` |

`committed` 在流的 `end` 上，`completed` 在 `turn/end` 上。同一次正常回答里先 `committed`，再 `step/end`，最后才是 `completed`。

`turn/end.reason.kind` 还可以是 `error`、`aborted`、`max-tokens`、`blocked`。`completed` 表示正常收工。

共享流，以及在 `open` 时就绑住一场对话的 `session/follow`、`job/list`。前三条建连时不带 `sessionId`，靠后续帧里的字段点名对话。后两条绑在打开参数上，之后的帧可以只带 `streamId`。

| 流 | 作用 | 点名方式 | 主要帧 |
|---|---|---|---|
| `workspace/follow` | 工作区全表，不绑某一场对话。之后的变化是 `upsert`、`remove`、`order`、`archived`、`pinned` | 记录上的 `workspaceId`、`sessionIds` | `baseline`，之后是上列变化帧 |
| `$events` | 整页一条。`ready.clientId` 标识这一次浏览器连接，用来对上 HTTP 回执。会话是否在跑靠后面的 `emit` | `emit` 参数里的 `sessionId` | `ready`，以及 `api-session/*` |
| `session/control` | 所有会话的投影初值。之后只推变过的键 | 每帧 `sessionId` | `baseline`，之后是 `projection` |
| `session/follow` | 某一场对话的历史和模型流。服务端只把该会话的日志推进这一路。另一场对话是另一次 `open` | 打开参数 `address.sessionId` | `snapshot`，然后 `event` 与 `assistant-stream` |
| `job/list` | 该会话可见的后台任务。盯某一条输出要另开 `job/follow` | 打开参数里的 `sessionId` | `rows`。有任务时数组非空 |

`api-session/*` 不在 `session/follow` 上，而在 `$events`：

| 事件 | 作用 |
|---|---|
| `api-session/status` | `true` / `false`，输入区是否显示正在跑 |
| `api-session/activity` | 时间戳，刷新最近活跃 |
| `api-session/error` | 这一轮的错误文本 |
| `api-session/added`、`removed` | 会话进入或离开列表 |

## 4. 协议里还有、正常完成路径上不出现的

这些不加进上面的时序图。连接关闭、宿主反问、任务输出和终端是另一条打开路径，没有固定插在这一轮的哪一步。其余事件发生时仍走这场对话的 `session/follow`，只是 `event.type` 不同，先后也不固定。

外壳没有缺字段。下面这些是同一条 `remote.mux` 上的其它分支。

连接帧：浏览器的 `item`、`end`、`cancel`，服务器的 `end`、`error`。五条流一直开着只读时不会出现。

`$events` 的 `value` 还可以是 `waterfall`（宿主向页面提问并等待回答）和 `cancel`。`emit` 的事件名清单在 `API_REMOTE_FORWARDED_EVENTS`。

页面在这条路径上没打开的流：`job/follow`（`opened` / `output` / `status`）、`terminal/follow`、`terminal/retain`。

`session/follow` 上，模型要调工具时还会有 `tool-call-delta`，以及 `block-start` / `block-end` 的 `tool-call`。日志里对应 `tool/call` 和 `tool/result`。正常说完、没有调工具的一轮里不会出现。

打开 follow 时的 `snapshot.records` 里还有更早轮次的事件，不属于这一轮的实时帧：`tool/call`、`tool/result`、`system/message`、`developer/message`、`request/header`、`request/context`、`session/title`、`session/title-llm-request`、`permission/preset`、`sandbox/mode`、`approval/policy`。

仓库登记的会话事件有 62 种。下面这些在一次只把话说完的提问里不会出现，但动作发生时仍会作为 `session/follow` 的 `event` 推送：

- 失败与重试：`assistant/attempt`、`llm/retry`、`llm/retry-started`
- 压缩：`compaction/start`、`compaction/end`、`compaction/summary`、`compaction/prune`、`compaction/throttled`
- 审批：`approval/asked`、`approval/decided`
- 子代理与协作：`subagent/catalog`、`subagent/descriptor`、`team/member`、`team/task`、`team/message/queued`、`team/message/delivered`
- 计划与待办：`plan/mode`、`todo/write`、`goal/change`
- 工具编排：`tool/ptc-dispatch`、`tool/ptc-dispatch-start`、`tool-workflow/*`
- 其它：`command/run`、`command/done`、`hook/invoked`、`hook/result`、`model/selection`、`working-directory/change`、`agent-preset/selected`、`deliverables/presented`、`image/offload`、`feedback/record`

它们不是另一条 socket，只是 `event.type` 不同。
