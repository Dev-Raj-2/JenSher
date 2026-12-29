from .config import get_config


class BedrockClient:
    provider = "bedrock"

    def __init__(self, config=None):
        import boto3

        config = config or get_config()

        if config.bedrock_model_arn:
            self.model_id = config.bedrock_model_arn
        else:
            raise SystemExit(
                "No Bedrock model ARN configured.\n"
                "Run 'jcli configure' and provide your Bedrock model ID or inference profile ARN,\n"
                "or set provider to \"anthropic\" to use the Anthropic API directly.\n"
                "Format: arn:aws:bedrock:<region>:<account-id>:application-inference-profile/<profile-id>"
            )

        aws_profile = config.aws_profile
        # Region comes from config, then AWS_REGION / AWS_DEFAULT_REGION, then the
        # AWS profile's own default (boto3 resolves that when region_name is None).
        aws_region = config.resolved_aws_region

        if aws_profile:
            session = boto3.Session(profile_name=aws_profile, region_name=aws_region)
        else:
            session = boto3.Session(region_name=aws_region)
        self.client = session.client("bedrock-runtime")
        self._aws_profile = aws_profile

    @property
    def aws_profile(self) -> str:
        return self._aws_profile

    @property
    def model_name(self) -> str:
        arn = self.model_id
        for name in ("sonnet", "opus", "haiku", "claude"):
            if name in arn.lower():
                return f"Claude {name.capitalize()}"
        profile_id = arn.split("/")[-1] if "/" in arn else arn
        return f"Bedrock ({profile_id[:8]})"

    def converse(self, system_prompt: str, messages: list, tool_config: dict = None) -> dict:
        kwargs = {
            "modelId": self.model_id,
            "system": [{"text": system_prompt}],
            "messages": messages,
            "inferenceConfig": {"maxTokens": 4096, "temperature": 0.3},
        }
        if tool_config and tool_config.get("tools"):
            kwargs["toolConfig"] = tool_config
        return self.client.converse(**kwargs)

    def converse_stream(self, system_prompt: str, messages: list, tool_config: dict = None):
        kwargs = {
            "modelId": self.model_id,
            "system": [{"text": system_prompt}],
            "messages": messages,
            "inferenceConfig": {"maxTokens": 4096, "temperature": 0.3},
        }
        if tool_config and tool_config.get("tools"):
            kwargs["toolConfig"] = tool_config
        response = self.client.converse_stream(**kwargs)
        return response["stream"]
