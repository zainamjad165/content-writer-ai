"""Create and download a native-resolution vertical MP4."""
from studio_ui import initialize_workspace, render_video_maker, render_workspace_footer

initialize_workspace(active_page="video")
render_video_maker()
render_workspace_footer()
