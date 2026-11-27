
First we should build the Docker image for the MCP service.

docker build -f Dockerfile.mcp -t <registry>/boirq-mcp:<tag> .
docker push <registry>/boirq-mcp:<tag>

Update the tag in the deployment file manually.

Then log in to keeper
$apiKey = keeper get <record-uid> -f password



kubectl create secret generic boirq-mcp-api-key `
  -n boirq `
  --from-literal="api-key=$apiKey" `
  --dry-run=client -o yaml | kubectl apply -f -

Finally, apply the updated deployment file.
kubectl apply -f boirq-mcp-deployment.yaml


kubectl create secret generic boirq-embedding-credentials -n boirq --from-env-file=.env.embed --dry-run=client -o yaml | kubectl apply -f -+