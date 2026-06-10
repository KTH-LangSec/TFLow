# TFLow: Data flow analysis for Terraform Configurations

TFLOw is a static analysis tool for Terraform that builds propagation graphs over resources, variables, locals, outputs, modules, and file/template dependencies, enabling downstream reachability and data-flow reasoning across real infrastructure code. It is designed to help identify how values move through a configuration and to support repository-scale analysis, including remote-module handling when Terraform has already been initialized.

## Structure
This directory contains TFLow's source code, utilities, and experiment artifacts used to extract and analyze Terraform propagation graphs. The main components include:

- `TFLow.py`: CLI entry point for generating graphs and running query/path analysis.
- `pg_extractor/`: Core extractor and graph implementation, including parsing ASTs, node/edge construction, and reachability analysis from configuration files.
- `runner.py`: Helper script for running analyses on datasets folders.
- `source-sink-pairs.jsonc`: Configuration file listing source/sink pairs used by the analysis.
- `results/`: Default directory for storing graphs and reachability analysis results.
- `tests/`: Test cases for the extractor to validate the graph.
- `requirements.txt`: Python dependencies needed to run the tool.
- `TerraDS-data/`: list of Terraform projects used to evaluate the tool.

## TFLow Usage

1. Install the required Python dependencies:

   ```bash
   pip install -r requirements.txt
   ```

2. Generate a data flow graph for a Terraform project:

   ```bash
   python3 TFLow.py \
     --generate /path/to/terraform-project \
     -o output.json
   ```

   This scans the project for Terraform roots, builds the graph, and writes both `output.json` and `output.dot` representations.

3. If the project uses remote modules, initialize Terraform first and enable module resolution:

   ```bash
   terraform init
   python3 TFLow.py \
     --generate --include-remote-modules /path/to/terraform-project \
     -o output.json
   ```

4. Query reachability in an existing graph:

   ```bash
   python3 TFLow.py \
     --query \
     --graph output.json \
     --source "var.some_input" \
     --sink "module.some_module.aws_resource.example"
   ```

5. Print all paths that include a node (source, sink or intermediate):

   ```bash
   python3 TFLow.py \
     --paths \
     --graph output.json \
     --node "module.some_module.aws_resource.example"
   ```
6. Get help on all options:

   ```bash
   python3 TFLow.py --help
   ```
The tool is designed for static analysis and reachability checks over Terraform configurations, and the generated JSON graph is reused for later inspection.

## Running TFLow on a Dataset

`runner.py` provides a simple way to run TFLow on a folder of Terraform projects. It scans each project, generates data flow graphs using `TFLow.py`, and writes the outputs into the `results/` directory. 

### Usage

Wrapper script works in three mode, `--app-id` and `all` and `--app-ids-file`.

#### `--app-id` mode
Runs on a single repository specified. Example:
```bash 
python runner.py --app-id path_to_project --db path_to_mysqlite_db
```
#### `all` mode
Runs on all repositories in the dataset. Example:
```bash
python runner.py --all --db path_to_mysqlite_db
```
#### `--app-ids-file` mode
Runs on a list of repositories specified in a json file. Example:
```bash
python runner.py --app-ids-file path_to_target_ids_file --dataset-path path_to_ds --db path_to_mysqlite_db
```
For RQ1 reachability analysis, we run `runner.py` in `--app-ids-file` mode: 
```bash
python runner.py --app-ids-file ./TerraDS-data/20k-ds.json --dataset-path path_to_ds --db path_to_dataset.sqlite
```
### All Options

- `--app-id PATH`: analyze one specific Terraform project directory.
- `--all`: analyze every project under the configured dataset path.
- `--app-ids-file FILE`: analyze a list of project IDs or paths read from a JSON file.
- `--dataset-path PATH`: root directory of the dataset to scan when using `--all` or `--app-ids-file`.
- `--db PATH`: SQLite database file used to store intermediate or summary results.
- `--max-workers N`: optional parallelism limit for processing repositories.
- `--help`: print the command-line help and exit.
- `--discard-per-app-outputs`: if set, do not write per-repository graph outputs to disk (avoid disk usage)
- `--reachability-config PATH`: path to the JSON file specifying source/sink pairs for reachability analysis (default: `source-sink-pairs.jsonc`).
- `--resume-from-summary`: if set, skip graph generation and reachability analysis for already finished repositories based on the database summary table 
- `--skip-terraform-init`: if set, do not run `terraform init` before graph generation, speeding up the process but potentially missing remote module data. 