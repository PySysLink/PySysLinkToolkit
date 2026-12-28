# PySysLinkToolkit
Python library to compile pslk files to PySysLinkBase simulable yaml files using templates, and to manage PySysLinkBase simulations


## Log messages
`pysyslink compile` and `pysyslink run` write their messages to the standard error, together with the ones of the simulation engine, so they can be redirected with `2> log.txt`. By default they only show errors and warnings:

- `--log-level silent`, `error` or `warning`: less messages, or the default ones.
- `--verbose ports,solver,plugin/fmu`: also the debug messages of these topics, of the toolkit, the engine or its plugins. A component, like `toolkit` or `engine`, selects all its topics.
- `--extra-verbose`: all the messages.

`pysyslink --list-log-topics` shows the topics.

In a Python plugin, use `pysyslink_toolkit.logs.get_logger("compile")`, that returns a logger of the `logging` module, with one of the topics of the toolkit.

## Toolkit configuration file
Lists the folders where the plugins are searched, in `plugin_paths`. All relative paths on this file are relative to the file itself, not to the working directory:

```yaml
plugin_paths:
  - /usr/local/lib/pysyslink_plugins
  - ./my_plugins
```

## Submodels
A submodel is a system saved in its own `.spslk` file, that is used as a block in other models or submodels: a `submodel` block of `subsystems_library`, whose property `SubmodelPath` is the file. Its ports are the `input_port` and `output_port` blocks of the top level of the file, with a different `PortIndex` each, from 0.

It can not be simulated by itself. The simulation options and the toolkit configuration are the ones of the model that uses it. Instead of them, the file has:

- `mask`: the parameters of the block and how it is drawn, in YAML. The syntax is the one of the block types of the plugins, without the ports. The keys are `configurationValues`, `blockText`, `blockTextExpression`, `blockShape`, `blockWidth` and `blockHeight`.
- `initialization_script`: Python code that can compute more variables from the parameters.

```yaml
configurationValues:
  - {name: Kp, type: double, defaultValue: 1.0, label: Proportional gain}
  - {name: Ti, type: double, defaultValue: 0.5, unit: s, min: 0}
blockText: PI
```

```python
Ki = Kp / Ti
```

The blocks of a submodel can use the variables of the system where it is, the parameters of its mask and the variables of its script. If they have the same name, the last ones are used. Each block has its own variables, that do not change the ones of the model or of the other submodels. The values of the parameters are expressions with the variables of the system where the block is.

The relative paths are relative to the file where they are written.

## Expressions in texts
The numeric properties are Python expressions. The texts, enumerations and paths are used as they are, as `double` could be both a text and a variable, except for the expressions inside of `${}`: `${name}` or `results/${name}_${2 * n}.csv`. `$${` is the text `${`. Code is never evaluated.

If an expression can not be evaluated, for example because a variable is not defined yet, the block is drawn with the expression as it is written, and keeps its ports if their number depends on it. The error is shown in the properties of the block, and when the model is compiled.

## Block palette
The editor shows the blocks organized in categories, as defined by the [default block palette](src/pysyslink_toolkit/block_palette/default_block_palette.yaml), installed with the toolkit. To use a different one, copy it, change it, and point to it from the toolkit configuration file:

```yaml
plugin_paths:
  - /usr/local/lib/pysyslink_plugins
block_palette_path: ./my_block_palette.yaml # Optional
```

The format is described at the top of the default file. Installed blocks that are not in any category are shown under "Uncategorized", organized by library, and the ones listed as `hidden` are only shown when "Show hidden blocks" is checked on the palette.
