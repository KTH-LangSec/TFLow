# Playing with Fire

This repository contains the artifacts used in paper "Playing with Fire: A Systematic Study of Infrastructure-as-Code Security and its Ecosystem". 
It includes the evaluation results, the implementation of KICS queries using OPA, the confirmed proof-of-concept examples, and the TFLow analysis tooling that supports the paper's findings.

## What is included in this repository

- evaluation/
  - Experimental outputs for the paper's research questions.
  - Includes prevalence summaries, raw KICS results for defense mechanisms, and reachability artifacts used to compare findings across dataset.

- Implementation/
  - Scripts and detector logic used for prevalence analysis and defense-mechanism checks.

- PoCs/
  - PoCs that illustrate the threat classes discussed in the paper.
  - This includes the Class 2/3, Class 4, and Class 5 demonstrations used to explain the threats in practice.

- TFLow/
  - The Terraform dataflow analysis tool. 
  - Contains the extractor, graph logic, runner scripts used for data-flow and reachability experiments.

## Notes

Each folder contains a README with more details on the contents and how to run the code. 

## Updated TerraDS Dataset
We use updated version of the TerraDS dataset in evaluation. This dataset is accessible at [TerraDS GitHub Repository](https://figshare.com/s/c17bcc090520e61bf714). All IDs in the evaluation results correspond to the IDs in this updated dataset. 