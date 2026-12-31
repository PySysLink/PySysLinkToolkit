# PySysLink Toolkit

Python package that compiles and simulates the models of [PySysLink](https://github.com/PySysLink), an open source framework for the simulation of dynamic systems with block diagrams.

The models are drawn with the [extension of VS Code](https://marketplace.visualstudio.com/items?itemName=PySysLink.pysyslink-editor), which uses this package. It can also be used alone, to simulate the models from a terminal or from a script.

**[Documentation](https://pysyslink.readthedocs.io/en/latest/)** · [First model](https://pysyslink.readthedocs.io/en/latest/getting_started.html) · [Examples](https://github.com/PySysLink/PySysLinkExamples)

## Installation

It needs Linux and Python 3.10 or newer:

```bash
python -m pip install pysyslink-toolkit
```

The simulations also need the engine. Download the package for your distribution from the [releases of PySysLinkBaseBundle](https://github.com/PySysLink/PySysLinkBaseBundle/releases), and install it. All the steps are described in the [installation](https://pysyslink.readthedocs.io/en/latest/installation.html) page.

## Use

```bash
pysyslink run model.pslk
```

The model is simulated, and the results are saved in `model_simulation_output.json`. By default, a simulation takes 10 seconds. To change its options, write them in a file named `simulation_options.yaml` in the folder of the model:

```yaml
StopTime: 20
SolversConfiguration:
  default:
    ControlledSolver[string]: rosenbrock4_controller
```

More information in the documentation:

| Page | Content |
|---|---|
| [Command line](https://pysyslink.readthedocs.io/en/latest/command_line.html) | All the commands, and how to use them in a script |
| [Models and expressions](https://pysyslink.readthedocs.io/en/latest/models_and_expressions.html) | Files of a model, and variables in the properties of the blocks |
| [Simulation options](https://pysyslink.readthedocs.io/en/latest/simulation_options.html) | All the options, with their default values |
| [Toolkit configuration](https://pysyslink.readthedocs.io/en/latest/toolkit_configuration.html) | Folders with more blocks, and palette of the editor |
| [Creating blocks](https://pysyslink.readthedocs.io/en/latest/creating_blocks.html) | Libraries of blocks in Python and in C++ |

## Development

```bash
git clone https://github.com/PySysLink/PySysLinkToolkit.git
cd PySysLinkToolkit
pip install -e ".[test]"
pytest
```

A tag with the format `v0.4.0` publishes that version in PyPI. Write the same number in `pyproject.toml` before.

## License

[GNU General Public License, version 3](https://github.com/PySysLink/PySysLinkToolkit/blob/main/LICENSE), with the [PySysLink Plugin Exception](https://github.com/PySysLink/PySysLinkToolkit/blob/main/PLUGIN_EXCEPTION.md): the plugins that
add blocks to PySysLink can have any license, also a proprietary one.
