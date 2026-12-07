from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore",
                                      case_sensitive=False)

    github_token: str = ""
    github_repository: str = ""
    github_org: str = ""

    # Org SAML SSO lookup and team members (BR-002, BR-006). The workflow
    # fills it with the read-only App token (ADR-0011); empty in manual mode.
    # The default Actions GITHUB_TOKEN cannot read the SAML identity provider.
    sso_token: str = ""

    teams_channel_webhook: str = ""
    teams_dm_webhook: str = ""
    teams_deploy_webhook: str = ""     # deploy card; falls back to the channel

    user_map_path: str = ""

    # Registry of the scheduled routines (BR-007 to BR-009).
    repos_path: str = "config/repos.yml"

    # Deploy mode (BR-010, BR-011). Base and head fall back to the Jenkins
    # variables. The Jenkinsfile sets deploy_status; Jenkins exports build_url.
    notify_mode: str = ""
    deploy_project: str = ""
    deploy_env: str = ""
    deploy_base: str = ""
    deploy_head: str = ""
    deploy_status: str = ""            # success (default), failure or aborted
    build_url: str = ""
