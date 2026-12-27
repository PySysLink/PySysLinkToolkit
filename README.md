# PySysLinkToolkit
Python library to compile pslk files to PySysLinkBase simulable yaml files using templates, and to manage PySysLinkBase simulations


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
