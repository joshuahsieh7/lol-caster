#!/usr/bin/env bash
set -euo pipefail

# GPU Cast — run the full ReplayCaster pipeline (with TTS) on a DigitalOcean GPU droplet.
# Usage: ./scripts/gpu_cast.sh <droplet-ip> <match-id> [region]
#
# Example:
#   ./scripts/gpu_cast.sh 164.90.xxx.xxx NA1_5568968580 americas

if [ $# -lt 2 ]; then
    echo "Usage: $0 <droplet-ip> <match-id> [region]"
    exit 1
fi

DROPLET_IP="$1"
MATCH_ID="$2"
REGION="${3:-americas}"
SSH="ssh -o StrictHostKeyChecking=no root@${DROPLET_IP}"
REMOTE_DIR="/root/lol-caster"

echo "==> Setting up droplet ${DROPLET_IP}..."

# Check if already set up
if $SSH "test -d ${REMOTE_DIR}/.venv" 2>/dev/null; then
    echo "    Repo already set up, skipping install."
else
    echo "    Installing system dependencies..."
    $SSH "apt-get update -qq && apt-get install -y -qq python3-venv python3-pip ffmpeg git > /dev/null 2>&1"

    echo "    Cloning repo..."
    $SSH "rm -rf ${REMOTE_DIR} && git clone https://github.com/$(git remote get-url origin | sed 's|.*github.com[:/]||;s|\.git$||') ${REMOTE_DIR} 2>/dev/null || true"

    # If no remote, copy files directly
    if ! $SSH "test -d ${REMOTE_DIR}/replaycaster" 2>/dev/null; then
        echo "    No git remote found, copying files directly..."
        rsync -az --exclude '.venv' --exclude '__pycache__' --exclude '*.pyc' --exclude 'output.*' \
            "$(pwd)/" "root@${DROPLET_IP}:${REMOTE_DIR}/"
    fi

    echo "    Creating venv and installing with TTS deps..."
    $SSH "cd ${REMOTE_DIR} && python3 -m venv .venv && source .venv/bin/activate && pip install -q -e '.[tts]'"

    echo "    Fetching game assets..."
    $SSH "cd ${REMOTE_DIR} && source .venv/bin/activate && python scripts/fetch_assets.py"
fi

# Copy .env to droplet
echo "==> Syncing .env..."
scp -o StrictHostKeyChecking=no "$(pwd)/.env" "root@${DROPLET_IP}:${REMOTE_DIR}/.env"

# Run the pipeline
echo "==> Running full cast for ${MATCH_ID} (region: ${REGION})..."
$SSH "cd ${REMOTE_DIR} && source .venv/bin/activate && replaycaster cast ${MATCH_ID} --region ${REGION} -v --output cast_output.mp4"

# Download the result
echo "==> Downloading output..."
scp -o StrictHostKeyChecking=no "root@${DROPLET_IP}:${REMOTE_DIR}/cast_output.mp4" "./cast_output.mp4"
scp -o StrictHostKeyChecking=no "root@${DROPLET_IP}:${REMOTE_DIR}/cast_output.srt" "./cast_output.srt" 2>/dev/null || true

echo ""
echo "Done! Output: cast_output.mp4"
echo ""
echo "REMINDER: Destroy your GPU droplet when done to avoid charges!"
echo "  DigitalOcean console: https://cloud.digitalocean.com/droplets"
