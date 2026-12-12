"""Step 2: add optional details and create the requested content."""
from studio_ui import initialize_workspace, render_step2, render_workspace_footer

config = initialize_workspace(active_page="step2")
render_step2(config)
render_workspace_footer()
