import * as path from "path";
import * as cdk from "aws-cdk-lib";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as logs from "aws-cdk-lib/aws-logs";
import * as secretsmanager from "aws-cdk-lib/aws-secretsmanager";
import { Construct } from "constructs";

// Built by scripts/build_lambda.sh (cdk.json runs it before every synth).
const LAMBDA_DIR = path.join(__dirname, "..", "..", "build", "lambda");

export class SailingAgentStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    // The Anthropic API key. CDK creates it with a random placeholder; you set the
    // real value yourself with `aws secretsmanager put-secret-value`, so the key
    // never appears in code, CloudFormation or the repo.
    const apiKey = new secretsmanager.Secret(this, "AnthropicApiKey", {
      secretName: "sailing-agent/anthropic-api-key",
      description: "Anthropic API key for the sailing agent. Set with put-secret-value.",
      removalPolicy: cdk.RemovalPolicy.DESTROY, // prototype only
    });

    // The agent: invoked on demand, returns the JSON answer.
    const agentFn = new lambda.Function(this, "AgentFn", {
      runtime: lambda.Runtime.PYTHON_3_14, // must match PYTHON_VERSION in build_lambda.sh
      architecture: lambda.Architecture.ARM_64, // must match the --platform wheels
      handler: "sailing.handler.handler",
      code: lambda.Code.fromAsset(LAMBDA_DIR),
      timeout: cdk.Duration.seconds(60), // a run takes ~10–30 s: 3–4 model calls plus Open-Meteo
      memorySize: 512,
      environment: {
        ANTHROPIC_SECRET_ID: apiKey.secretName,
      },
      logGroup: new logs.LogGroup(this, "AgentFnLogs", {
        retention: logs.RetentionDays.ONE_MONTH,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      }),
    });

    // Least privilege: the function can read this one secret and nothing else.
    apiKey.grantRead(agentFn);

    new cdk.CfnOutput(this, "FunctionName", { value: agentFn.functionName });
    new cdk.CfnOutput(this, "SecretName", { value: apiKey.secretName });
  }
}
