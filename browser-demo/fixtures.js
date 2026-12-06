export const samples = [
  {
    "label": "Blue squares",
    "labelZh": "蓝色方块",
    "image": "./media/counting-squares-001.png",
    "task": {
      "schema_version": "1.1",
      "id": "counting-squares-001",
      "prompt": "How many blue squares are shown? Answer with a single digit.",
      "media": [
        "examples/assets/synthetic-v1/counting-squares-001.png"
      ],
      "expected_keywords": [
        "5"
      ],
      "scoring": {
        "type": "normalized_exact_match"
      },
      "metadata": {
        "dataset_version": "synthetic-v1.1",
        "category": "counting",
        "language": "en",
        "difficulty": "basic",
        "answer_format": "single digit",
        "source": "project-generated",
        "generator": "scripts/generate_synthetic_images.py",
        "license": "Apache-2.0"
      }
    }
  },
  {
    "label": "Object positions",
    "labelZh": "物体位置",
    "image": "./media/spatial-left-001.png",
    "task": {
      "schema_version": "1.1",
      "id": "spatial-left-001",
      "prompt": "Is the red circle to the left or right of the blue triangle? Answer with one word.",
      "media": [
        "examples/assets/synthetic-v1/spatial-left-001.png"
      ],
      "expected_keywords": [
        "left"
      ],
      "scoring": {
        "type": "normalized_exact_match"
      },
      "metadata": {
        "dataset_version": "synthetic-v1.1",
        "category": "spatial-reasoning",
        "language": "en",
        "difficulty": "basic",
        "answer_format": "one word",
        "source": "project-generated",
        "generator": "scripts/generate_synthetic_images.py",
        "license": "Apache-2.0"
      }
    }
  },
  {
    "label": "Receipt total",
    "labelZh": "收据总价",
    "image": "./media/receipt-cafe.png",
    "task": {
      "schema_version": "1.2",
      "id": "receipt-cafe-total",
      "prompt": "What is the receipt total in dollars? Answer with one number only, without a currency symbol.",
      "media": [
        "examples/assets/synthetic-docs-v1/receipt-cafe.png"
      ],
      "scoring": {
        "type": "numeric_tolerance",
        "target": 8.37,
        "absolute_tolerance": 0.01
      },
      "metadata": {
        "dataset_version": "synthetic-docs-v1",
        "category": "document-key-value",
        "language": "en",
        "difficulty": "basic",
        "answer_format": "single number",
        "source": "project-generated",
        "generator": "scripts/generate_synthetic_documents.py",
        "license": "Apache-2.0"
      }
    }
  }
];
