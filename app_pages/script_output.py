"""Review generated content and hand it off to the video maker."""
from studio_ui import initialize_workspace, render_script_output, render_workspace_footer

config = initialize_workspace(active_page="output")
render_script_output(config)
render_workspace_footer()
