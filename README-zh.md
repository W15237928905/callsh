# Callsh — 重新思考命令行语法

[English](README.md)

**把命令写成函数调用。**

Callsh 是一个命令行语法的概念验证。交互式 Shell 提供 `file.copy`、`file.list`
和 `process.run` 三个操作。

## 为什么要做 Callsh？

传统命令行有多种传参方式，例如 `-abc`、`-a -b -c`、`-avalue`、`-a value`、
`--opt=value` 和 `--opt value`。各个程序自行决定接受哪些形式，以及如何解释位置参数。
这些惯例保留了长期积累的兼容性，让常用命令更容易快速输入，也支撑了庞大的工具生态。

Callsh 探索的是另一种取舍。写出完整的参数名需要多敲几个字符，也让读者直接看到每个值的用途。

## 像函数一样调用命令

```text
file.copy source="hello world.txt" destination=backup.txt force=false
```

这条命令调用 `file.copy`，并传入三个命名参数。操作路径决定调用哪个操作，
操作的参数定义则规定参数名、类型、是否必填和默认值。

### 操作路径

命令开头是操作路径。用点号表示逻辑层级，例如 `file.copy` 或
`namespace.namespace.action`。解析器支持任意层级。每一段以 ASCII 字母或下划线开头，
其后还可以使用数字。名称区分大小写。

### 只使用命名参数

每个参数都采用 `key=value` 形式。参数名遵循与操作路径各段相同的命名规则。
不同参数的书写顺序不影响调用含义。单独出现的词、选项标志或 `--` 分隔符都会引发语法错误。
像 `-draft.txt` 这样的值可以直接写在等号后面。

### 显式的值

不加引号的字符串可以包含 `=` 和 `-`。含有空白字符或引号的字符串用双引号包起来，
空字符串写作 `""`。在双引号内，`\"` 表示双引号字符，`\\` 表示反斜杠。
在不加引号的字符串中，反斜杠按字面值处理。

布尔参数只接受不加引号的小写 `true` 和 `false`。省略可选参数时，采用该操作定义的默认值。

### 确定性解析

每个参数的第一个等号将参数名和值分开。例如，`source=a=b.txt` 将字符串
`a=b.txt` 传给 `source`。引号之外的空白字符分隔参数。所有操作共用同一套解析规则。
解析完成后，操作查找和参数校验会对未知操作、未知参数、重复参数、缺少必填参数和无效参数值给出明确报错。

### 统一的语法形式

```text
action.path key=value key=value
```

字符串、布尔值，以及传统命令行按位置传入的值，都使用这一形式。参数名完整写出，
双引号让带空格的字符串作为 `key=value` 中的一个值来解析。

## 架构

```text
                  Callsh Core
                       |
               Operation Registry
                       |
              handler(**arguments)
                       |
             +---------+---------+
             |                   |
       callsh_file.py     callsh_process.py
             |                   |
      Native Operations    External Process
             |                   |
             +---------+---------+
                       |
                    Terminal
```

`operations.toml` 是受信任的本地**函数暴露清单**。每条声明将一个 Callsh 操作路径映射到
一个 Python 函数。Shell 只调用清单中显式声明的函数。

```toml
[operations]
"file.copy" = "callsh_file.copy"
"file.list" = "callsh_file.list"
"process.run" = "callsh_process.run"
```

Callsh 在启动时读取清单并内省各个已注册函数的签名。函数签名是参数名、类型和默认值的
**单一事实来源**。每个参数必须是仅限关键字参数，并标注为 `str` 或 `bool`。
没有默认值的参数为必填参数。

例如，`file.copy source=a.txt destination=b.txt force=true` 经过校验后，
`true` 被转换为 `True`，命名参数作为 Python 关键字参数传入函数。

```python
callsh_file.copy(source="a.txt", destination="b.txt", force=True)
```

Shell 核心负责解析、校验并调用已注册的函数。各函数负责自身的行为。
例如，`file.list` 直接打印路径，`process.run` 由子进程自行处理输入输出。
两者使用相同的 `key=value` 语法和分发机制。

新增操作时，定义函数并添加清单条目。修改参数时，更新函数签名及对应实现。
两种变更都在重新启动后生效，Shell 核心沿用原有的调用机制。

## 与传统命令行的比较

下面的命令表达了相近的操作意图。

| 意图 | 传统命令行 | Callsh |
| --- | --- | --- |
| 复制文件并保护已有目标 | `cp -n a.txt b.txt` | `file.copy source=a.txt destination=b.txt force=false` |
| 复制文件并允许覆盖 | `cp -f "hello world.txt" backup.txt` | `file.copy source="hello world.txt" destination=backup.txt force=true` |
| 递归列出目录内容 | `ls -AR -- .` | `file.list path=. recursive=true` |

已有目标受到覆盖保护时，Callsh 会报错。列出目录内容时，每行输出一个相对于指定目录的路径。

## 快速开始

Callsh 需要 Python 3.11 或更高版本，用于加载标准库中的 `tomllib` 模块。
在仓库根目录运行以下命令。

```sh
python3 callsh.py
```

```text
Callsh — An experimental function-oriented shell
callsh> file.list path=.
```

在类 Unix 终端中，按 Ctrl+D 退出。在同一目录运行 `python3 -m unittest -v` 执行测试。
清单位于 `callsh.py` 同目录，也可以在其他工作目录通过脚本路径启动 Callsh。

## 示例

列出当前目录的内容，或递归列出指定目录的内容。

```text
file.list path=.
file.list path="my project" recursive=true
```

复制当前目录中的已有文件。

```text
file.copy source=a.txt destination=b.txt
file.copy source="hello world.txt" destination=backup.txt force=true
file.copy source=-draft.txt destination="draft=backup.txt"
```

| 操作 | 必填字符串参数 | 可选布尔参数 |
| --- | --- | --- |
| `file.copy` | `source`、`destination` | `force`，默认 `false` |
| `file.list` | `path` | `recursive`，默认 `false` |

`file.copy` 复制单个普通文件的内容。默认情况下，已有目标受到覆盖保护。
带覆盖保护的复制使用硬链接创建目标文件，因此目标文件系统需要支持硬链接。
指定 `force=true` 时，复制完成后才会替换目标路径对应的目录项。目标的上级目录必须已存在。

`file.list` 会列出隐藏条目。递归列出时，指向子目录的符号链接也会作为条目显示，遍历到链接本身为止。

## 外部程序执行

`process.run` 在前台执行外部程序。必填字符串参数 `program` 是可执行文件路径，或能在
`PATH` 中找到的程序名。可选字符串参数 `args` 是一个 JSON 字符串数组，默认值为 `[]`。
用 Callsh 的双引号包住整个值，并把 JSON 内部的双引号写作 `\"`。
操作解析数组后，按顺序传入每个元素，并使用 `shell=False` 启动程序。

```text
process.run program=git args="[\"status\"]"
process.run program=ls args="[\"-l\",\"-a\"]"
process.run program=python args="[\"--version\"]"
```

子进程继承 Callsh 的标准输入、标准输出、标准错误、环境变量和当前工作目录。
Callsh 等待子进程退出，返回提示符时会报告非零退出状态。前台程序按自身行为处理 Ctrl+C。
交互式程序也采用相同的调用方式。
例如，如果已安装的 Python 程序名为 `python`，可以启动解释器，再用 `exit()` 返回 Callsh。

```text
callsh> process.run program=python
>>> print("Hello Callsh")
Hello Callsh
>>> exit()
callsh>
```

原生操作和外部程序都使用同一套 Callsh 语法。下面是复制文件的两种调用方式。

```text
file.copy source=a.txt destination=b.txt force=true
process.run program=cp args="[\"-f\",\"a.txt\",\"b.txt\"]"
```

Bash 的 `export`、`cd` 和 `alias` 是在 Bash 自身进程中生效的内置命令。
`process.run` 接受可执行程序。即使子 Shell 修改了环境变量或工作目录，变更也只在该子进程及其后代中生效。

## 非目标

Callsh 的范围限于命令行语法实验。生产级 Shell 的功能和与现有 Shell 的兼容性均超出这一范围。

- 管道、输入输出重定向和输出捕获
- 环境变量和工作目录管理、变量展开和通配符展开
- 脚本、控制流、后台任务、终端任务控制和完整信号处理
- 插件、自动补全和结构化类型系统
- 目录复制和文件元数据保留
