import json
import os
import copy

# Automatically generates paths: 
# "results_rq1_split_1/rq1_results_summary.json" up to split_6
FILE_PATHS = [f"results_rq1_split_{i}/rq1_results_summary.json" for i in range(1, 7)]

OUTPUT_FILE = "final-rq1.json"

def merge_rq1_results(file_paths):
    merged_data = {}
    
    for file_path in file_paths:
        if not os.path.exists(file_path):
            print(f"Warning: '{file_path}' not found. Skipping.")
            continue
            
        with open(file_path, 'r') as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError:
                print(f"Error: '{file_path}' contains invalid JSON. Skipping.")
                continue

        # If this is the first valid file, use it as the base structure
        if not merged_data:
            merged_data = copy.deepcopy(data)
            # Update metadata to reflect that it's a merged file
            merged_data["metadata"]["scan_dir"] = "merged_all_splits"
            continue
            
        # 1. Merge Metadata
        merged_data["metadata"]["total_tf_files"] += data.get("metadata", {}).get("total_tf_files", 0)
        merged_data["metadata"]["total_tfvars_files"] += data.get("metadata", {}).get("total_tfvars_files", 0)
        
        # 2. Merge Sources
        merged_data["sources"]["total"] += data.get("sources", {}).get("total", 0)
        for k, v in data.get("sources", {}).get("counts", {}).items():
            merged_data["sources"]["counts"][k] = merged_data["sources"]["counts"].get(k, 0) + v
        for k, v in data.get("sources", {}).get("by_file_count", {}).items():
            merged_data["sources"]["by_file_count"][k] = merged_data["sources"]["by_file_count"].get(k, 0) + v

        # 3. Merge Sinks
        merged_data["sinks"]["total"] += data.get("sinks", {}).get("total", 0)
        for section in ["counts", "by_category", "by_file_count"]:
            for k, v in data.get("sinks", {}).get(section, {}).items():
                merged_data["sinks"][section][k] = merged_data["sinks"][section].get(k, 0) + v

        # 4. Merge Source-Sink Co-occurrences
        for k, v in data.get("source_sink_cooccurrence", {}).items():
            merged_data["source_sink_cooccurrence"][k] = merged_data["source_sink_cooccurrence"].get(k, 0) + v

        # 5. Merge Threat Class Coverage
        for k, v in data.get("threat_class_coverage", {}).items():
            merged_data["threat_class_coverage"][k] = merged_data["threat_class_coverage"].get(k, 0) + v
        
        # 6. Merge Builtin Secrets Detected
        merged_data["builtin_secrets_detected"] += data.get("builtin_secrets_detected", 0)

    return merged_data

def main():
    print(f"Starting to merge files...")
    final_data = merge_rq1_results(FILE_PATHS)
    
    if final_data:
        with open(OUTPUT_FILE, 'w') as f:
            json.dump(final_data, f, indent=2)
        print(f"Successfully merged files into '{OUTPUT_FILE}'.")
    else:
        print("No data was merged. Please check that the script is running in the parent directory of your split folders.")

if __name__ == "__main__":
    main()