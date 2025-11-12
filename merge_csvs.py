#!/usr/bin/env python3
"""
merge_csvs.py

A script to merge multiple CSV files into a single consolidated CSV file.
Specifically designed to merge temporary CSV files created during scraping.

Usage:
    python merge_csvs.py --input-pattern "nadperfume_products_temp_*.csv" --output "nadperfume_products_consolidated.csv"
Or:
    python merge_csvs.py --input-dir "." --output "merged_products.csv"
"""

import argparse
import csv
import glob
import os
import sys
from pathlib import Path

def find_csv_files(input_pattern=None, input_dir=None, exclude_patterns=None):
    """Find CSV files to merge based on pattern or directory."""
    csv_files = []
    
    if exclude_patterns is None:
        exclude_patterns = ['consolidated', 'merged', 'final']
    
    if input_pattern:
        # Use glob pattern
        csv_files = glob.glob(input_pattern)
    elif input_dir:
        # Find all CSV files in directory
        csv_files = glob.glob(os.path.join(input_dir, "*.csv"))
    
    # Filter out files that match exclude patterns
    filtered_files = []
    for file_path in csv_files:
        filename = os.path.basename(file_path).lower()
        if not any(pattern in filename for pattern in exclude_patterns):
            filtered_files.append(file_path)
    
    # Sort files naturally (temp_10, temp_20, etc.)
    def natural_sort_key(text):
        import re
        def convert(text):
            return int(text) if text.isdigit() else text.lower()
        return [convert(c) for c in re.split('([0-9]+)', text)]
    
    filtered_files.sort(key=natural_sort_key)
    return filtered_files

def get_csv_info(file_path):
    """Get basic information about a CSV file."""
    try:
        with open(file_path, 'r', encoding='utf-8-sig', newline='') as f:
            reader = csv.reader(f)
            header = next(reader)
            row_count = sum(1 for _ in reader)
            return {
                'path': file_path,
                'header': header,
                'rows': row_count,
                'size': os.path.getsize(file_path)
            }
    except Exception as e:
        print(f"[ERROR] Could not read {file_path}: {e}")
        return None

def merge_csv_files(csv_files, output_path, remove_duplicates=True):
    """Merge multiple CSV files into one consolidated file."""
    if not csv_files:
        print("[ERROR] No CSV files found to merge.")
        return False
    
    print(f"[INFO] Found {len(csv_files)} CSV files to merge:")
    
    # Analyze all files first
    file_infos = []
    total_rows = 0
    common_header = None
    
    for csv_file in csv_files:
        info = get_csv_info(csv_file)
        if info:
            file_infos.append(info)
            total_rows += info['rows']
            print(f"  {os.path.basename(csv_file)}: {info['rows']} rows, {info['size']:,} bytes")
            
            # Check header consistency
            if common_header is None:
                common_header = info['header']
            elif common_header != info['header']:
                print(f"[WARN] Header mismatch in {csv_file}")
                print(f"  Expected: {len(common_header)} columns")
                print(f"  Found: {len(info['header'])} columns")
    
    if not file_infos:
        print("[ERROR] No valid CSV files found.")
        return False
    
    print(f"\n[INFO] Total rows to merge: {total_rows}")
    print(f"[INFO] Output file: {output_path}")
    
    # Track unique rows if removing duplicates
    seen_rows = set() if remove_duplicates else None
    merged_count = 0
    skipped_count = 0
    
    # Create output file and merge
    try:
        with open(output_path, 'w', encoding='utf-8-sig', newline='') as output_file:
            writer = csv.writer(output_file)
            
            # Write header (use the first file's header)
            writer.writerow(common_header)
            
            # Process each input file
            for info in file_infos:
                print(f"[INFO] Processing {os.path.basename(info['path'])}...")
                
                try:
                    with open(info['path'], 'r', encoding='utf-8-sig', newline='') as input_file:
                        reader = csv.reader(input_file)
                        header = next(reader)  # Skip header
                        
                        for row_num, row in enumerate(reader, 1):
                            if remove_duplicates:
                                # Create a tuple of the row for hashing (skip ID column if it exists)
                                row_key = tuple(row[1:]) if len(row) > 1 else tuple(row)
                                
                                if row_key in seen_rows:
                                    skipped_count += 1
                                    continue
                                seen_rows.add(row_key)
                            
                            # Reassign ID if it's the first column
                            if row and len(row) > 0:
                                row[0] = str(merged_count + 1)  # New sequential ID
                            
                            writer.writerow(row)
                            merged_count += 1
                            
                            # Progress indicator for large files
                            if merged_count % 100 == 0:
                                print(f"  Processed {merged_count} rows...", end='\r')
                
                except Exception as e:
                    print(f"[ERROR] Failed to process {info['path']}: {e}")
                    continue
    
    except Exception as e:
        print(f"[ERROR] Failed to create output file {output_path}: {e}")
        return False
    
    print(f"\n[SUCCESS] Merged {merged_count} rows into {output_path}")
    if remove_duplicates and skipped_count > 0:
        print(f"[INFO] Skipped {skipped_count} duplicate rows")
    
    # Show final file info
    final_size = os.path.getsize(output_path)
    print(f"[INFO] Final file size: {final_size:,} bytes")
    
    return True

def main():
    parser = argparse.ArgumentParser(description="Merge multiple CSV files into a single consolidated file")
    parser.add_argument("--input-pattern", help="Glob pattern for input CSV files (e.g., '*_temp_*.csv')")
    parser.add_argument("--input-dir", help="Directory containing CSV files to merge", default=".")
    parser.add_argument("--output", help="Output consolidated CSV file path", required=True)
    parser.add_argument("--keep-duplicates", action="store_true", help="Keep duplicate rows (default: remove duplicates)")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be merged without actually merging")
    
    args = parser.parse_args()
    
    # Find CSV files
    if args.input_pattern:
        csv_files = find_csv_files(input_pattern=args.input_pattern)
    else:
        csv_files = find_csv_files(input_dir=args.input_dir)
    
    if not csv_files:
        print("[ERROR] No CSV files found to merge.")
        print("Tips:")
        print("  - Check your input pattern or directory")
        print("  - Make sure CSV files exist")
        print("  - Files with 'consolidated', 'merged', or 'final' in name are excluded by default")
        sys.exit(1)
    
    # Show what will be merged
    print(f"[INFO] Files to merge:")
    for f in csv_files:
        print(f"  {f}")
    
    if args.dry_run:
        print("\n[DRY RUN] Would merge the above files. Use --output to actually merge.")
        return
    
    # Check if output file exists
    if os.path.exists(args.output):
        response = input(f"\n[WARN] Output file '{args.output}' already exists. Overwrite? (y/N): ")
        if response.lower() not in ['y', 'yes']:
            print("Cancelled.")
            return
    
    # Perform the merge
    remove_duplicates = not args.keep_duplicates
    success = merge_csv_files(csv_files, args.output, remove_duplicates)
    
    if success:
        print(f"\n[DONE] Successfully merged {len(csv_files)} files into '{args.output}'")
    else:
        print(f"\n[FAILED] Could not complete merge operation")
        sys.exit(1)

if __name__ == "__main__":
    main()