from fastapi import APIRouter

from anime_ai.api.v1 import auth as auth_routes
from anime_ai.api.v1 import character as character_routes
from anime_ai.api.v1 import critic as critic_routes
from anime_ai.api.v1 import director as director_routes
from anime_ai.api.v1 import episode as episode_routes
from anime_ai.api.v1 import generation as generation_routes
from anime_ai.api.v1 import input as input_routes
from anime_ai.api.v1 import jobs as jobs_routes
from anime_ai.api.v1 import llm as llm_routes
from anime_ai.api.v1 import media as media_routes
from anime_ai.api.v1 import memory as memory_routes
from anime_ai.api.v1 import production as production_routes
from anime_ai.api.v1 import storyboard as storyboard_routes
from anime_ai.api.v1 import story as story_routes
from anime_ai.api.v1 import training as training_routes
from anime_ai.api.v1 import world as world_routes

api_router = APIRouter()
for route in (
    auth_routes.router, input_routes.router, llm_routes.router, story_routes.router,
    character_routes.router, episode_routes.router, storyboard_routes.router,
    memory_routes.router, critic_routes.router, production_routes.router,
    jobs_routes.router, director_routes.router, world_routes.router,
    generation_routes.router, media_routes.router, training_routes.router,
):
    api_router.include_router(route)
