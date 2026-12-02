"""Run the ad performance aggregator: python aggregator.py --input ad_data.csv --output results/"""

import sys

from ad_aggregator.cli import main

# The guard is required: worker processes are started with "spawn" on macOS,
# which re-imports this module in every worker.
if __name__ == "__main__":
    sys.exit(main())
