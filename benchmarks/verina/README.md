---
license: apache-2.0
dataset_info:
  features:
  - name: id
    dtype: string
  - name: description
    dtype: string
  - name: lean_code
    dtype: string
  - name: signature
    struct:
    - name: name
      dtype: string
    - name: parameters
      sequence:
      - name: param_name
        dtype: string
      - name: param_type
        dtype: string
    - name: return_type
      dtype: string
  - name: metadata
    struct:
    - name: upstream
      struct:
      - name: name
        dtype: string
      - name: link
        dtype: string
      - name: task_id
        dtype: string
      - name: student_id
        sequence: int64
  - name: tests
    sequence:
    - name: input
      dtype: string
    - name: expected
      sequence: string
    - name: unexpected
      sequence: string
  - name: reject_inputs
    sequence:
    - name: input
      dtype: string
  - name: difficulty
    dtype: string
  splits:
  - name: train
    num_bytes: 613699
    num_examples: 189
  download_size: 214167
  dataset_size: 613699
configs:
- config_name: default
  data_files:
  - split: train
    path: data/train-*
---

# Verina: Benchmarking Verifiable Code Generation

Check out [GitHub](https://github.com/sunblaze-ucb/verina) for more information.