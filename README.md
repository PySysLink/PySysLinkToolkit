# PySysLinkToolkit
Python library to compile pslk files to PySysLinkBase simulable yaml files using templates, and to manage PySysLinkBase simulations


## Log messages
`pysyslink compile` and `pysyslink run` write their messages to the standard error, together with the ones of the simulation engine, so they can be redirected with `2> log.txt`. By default they only show errors and warnings:

- `--log-level silent`, `error` or `warning`: less messages, or the default ones.
- `--verbose ports,solver,plugin/fmu`: also the debug messages of these topics, of the toolkit, the engine or its plugins. A component, like `toolkit` or `engine`, selects all its topics.
- `--extra-verbose`: all the messages.

`pysyslink --list-log-topics` shows the topics.

In a Python plugin, use `pysyslink_toolkit.logs.get_logger("compile")`, that returns a logger of the `logging` module, with one of the topics of the toolkit.

## Configuration files of a model
A model can have three files, and all of them are optional:

| File | Reserved name | Property of the `.pslk` | Without the file |
|---|---|---|---|
| [Simulation options](#simulation-options) | `simulation_options.yaml` | `simulation_configuration` | The default options |
| [Initialization script](#initialization-script) | `init_script.py` | `initialization_python_script_path` | The properties of the blocks can not use variables |
| [Toolkit configuration](#toolkit-configuration) | `toolkit_config.yaml` | `toolkit_configuration_path` | The plugins installed with the simulation engine, and the default block palette |

For each one of them, the first of these is used:

1. The file selected in the property of the `.pslk`, with a path relative to the folder of the model. It is an error if it does not exist.
2. The file with the reserved name in the folder of the model. All the models of the folder share it.
3. The default values.

### Simulation options
A YAML file with only the options to change. For example, to simulate 20 seconds with a solver for stiff systems:

```yaml
StopTime: 20
SolversConfiguration:
  default:
    ControlledSolver[string]: rosenbrock4_controller
```

The [default options](src/pysyslink_toolkit/simulation_options/default_simulation_options.yaml), installed with the toolkit, are the description of all of them and their default values. The most common ones are:

| Option | Default value | |
|---|---|---|
| `StartTime`, `StopTime` | `0`, `10` | Interval to simulate, in seconds |
| `RunInNaturalTime` | `false` | Simulate at the speed of a clock, multiplied by `NaturalTimeSpeedMultiplier` |
| `SolversConfiguration` | `odeint` with `runge_kutta_dopri5`, and tolerances of `1e-8` | Solvers of the continuous blocks |
| `SaveToJson` | `true` | Save the results, that the scopes need |
| `OutputJsonFile` | `<model>_simulation_output.json` | File with the results |
| `PluginDirs` | The ones of the installed engine | Folders with the plugins of the engine |
| `PluginConfiguration` | The libraries of the installed engine | Configuration of each plugin, like the version of Python |

The relative paths of this file are relative to the folder of the model. If you call `PySysLinkBase` directly, without the toolkit, there are no default values for all the options.

### Initialization script
A Python file. Its variables can be used in the properties of the blocks:

```python
import numpy as np

sample_time = 0.1
gain = np.sqrt(2)
```

### Toolkit configuration
A YAML file, whose relative paths are relative to the file itself. All its values are optional:

| Value | Default value | |
|---|---|---|
| `plugin_paths` | `[<installation>/lib/pysyslink_plugins]` | Folders where the plugins of the toolkit are searched |
| `block_palette_path` | The [default one](src/pysyslink_toolkit/block_palette/default_block_palette.yaml) | [Block palette](#block-palette) of the editor |
| `ngspice_library_path` | It is searched in the folders of the system | `libngspice.so`, for the Ngspice blocks |

`plugin_paths` replaces the default folder, so add it too if you also want the installed plugins:

```yaml
plugin_paths:
  - /usr/local/lib/pysyslink_plugins
  - ./my_plugins
```

`<installation>` is where `PySysLinkBase` is, for example `/usr/local` if it is `/usr/local/bin/PySysLinkBase`. If it is not in the `PATH`, the plugins are searched in `/usr/local`, `/usr` and `~/.local`.

## Submodels
A submodel is a system saved in its own `.spslk` file, that is used as a block in other models or submodels: a `submodel` block of `subsystems_library`, whose property `SubmodelPath` is the file. Its ports are the `input_port` and `output_port` blocks of the top level of the file, with a different `PortIndex` each, from 0.

It can not be simulated by itself. The simulation options and the toolkit configuration are the ones of the model that uses it. Instead of them, the file has:

- `mask`: the parameters of the block and how it is drawn, in YAML. The syntax is the one of the block types of the plugins, without the ports. The keys are `configurationValues`, `blockText`, `blockTextExpression`, `blockShape` (`square`, `triangle`, `circle` or `tag`, that is a square whose right side is a point), `blockWidth` and `blockHeight`.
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

## Goto and from blocks
They connect blocks without drawing the link. A `from` block of `routing_library` has the signal of the `goto` block with the same `Tag`, and a `goto` can have any number of `from` blocks.

Both have to be in the same system: a subsystem or a submodel has its own tags, that can be the same as the ones outside of it. There can only be one `goto` with each tag.

## Names of the signals
A link can have a name, that is only for the user: it does not change the simulation. The scopes show it in the legend of their plot, and it is the `label` of the signal in the custom plots. An input without a named link has the tag of its `from` block, or the name of the block where it comes from.

The names can have equations inside of `$`. Matplotlib only draws a part of LaTeX, and the interactive plots show them as they are written.

## Colors of the plots
The property "Plot theme" of a scope is `auto`, to use the theme of the editor, `light` or `dark`.

In a custom plot, the dark colors are the default ones of matplotlib while the script runs. A script that does not choose any color works with both themes. The colors that it chooses are not changed, so a line with `color="black"` can not be seen in a dark plot. For these cases there is the variable `plot_theme`, that is `"light"` or `"dark"`:

```python
plt.plot(signal.time, signal.values, color="white" if plot_theme == "dark" else "black")
```

A script with its own style, for example with `plt.style.use("ggplot")`, should use the `light` theme.

The plugins that give the HTML of a block have the theme of the editor in `high_level_block.theme`. The text and the tables already have the colors of the editor, so it is only needed for images or fixed colors.

## Notes
A `note` block of `annotations_library` is a text of the diagram, with LaTeX equations inside of `$` or `$$`. It is only for the editor: the notes are discarded when the model is compiled.

## Expressions in texts
The numeric properties are Python expressions. The texts, enumerations and paths are used as they are, as `double` could be both a text and a variable, except for the expressions inside of `${}`: `${name}` or `results/${name}_${2 * n}.csv`. `$${` is the text `${`. Code is never evaluated.

If an expression can not be evaluated, for example because a variable is not defined yet, the block is drawn with the expression as it is written, and keeps its ports if their number depends on it. The error is shown in the properties of the block, and when the model is compiled.

## Block palette
The editor shows the blocks organized in categories, as defined by the [default block palette](src/pysyslink_toolkit/block_palette/default_block_palette.yaml), installed with the toolkit. To use a different one, copy it, change it, and point to it from the toolkit configuration file:

```yaml
block_palette_path: ./my_block_palette.yaml
```

The format is described at the top of the default file. Installed blocks that are not in any category are shown under "Uncategorized", organized by library, and the ones listed as `hidden` are only shown when "Show hidden blocks" is checked on the palette.
