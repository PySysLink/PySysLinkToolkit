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

## Block palette
The editor shows the blocks organized in categories, as defined by the [default block palette](src/pysyslink_toolkit/block_palette/default_block_palette.yaml), installed with the toolkit. To use a different one, copy it, change it, and point to it from the toolkit configuration file:

```yaml
plugin_paths:
  - /usr/local/lib/pysyslink_plugins
block_palette_path: ./my_block_palette.yaml # Optional
```

The format is described at the top of the default file. Installed blocks that are not in any category are shown under "Uncategorized", organized by library, and the ones listed as `hidden` are only shown when "Show hidden blocks" is checked on the palette.
