#!/usr/bin/env node
import * as cdk from "aws-cdk-lib";
import { SailingAgentStack } from "../lib/sailing-agent-stack";

const app = new cdk.App();
new SailingAgentStack(app, "SailingAgentStack", {
  env: { account: process.env.CDK_DEFAULT_ACCOUNT, region: "us-west-2" },
});
