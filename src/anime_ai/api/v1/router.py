from fastapi import APIRouter

from anime_ai.api.v1 import character as character_routes
from anime_ai.api.v1 import critic as critic_routes
from anime_ai.api.v1 import episode as episode_routes
from anime_ai.api.v1 import input as input_routes
from anime_ai.api.v1 import jobs as jobs_routes
from anime_ai.api.v1 import llm as llm_routes
from anime_ai.api.v1 import memory as memory_routes
from anime_ai.api.v1 import production as production_routes
from anime_ai.api.v1 import storyboard as storyboard_routes
from anime_ai.api.v1 import story as story_routes

api_router = APIRouter()
api_router.include_router(input_routes.router)
api_router.include_router(llm_routes.router)
api_router.include_router(story_routes.router)
api_router.include_router(character_routes.router)
api_router.include_router(episode_routes.router)
api_router.include_router(storyboard_routes.router)
api_router.include_router(memory_routes.router)
api_router.include_router(critic_routes.router)
api_router.include_router(production_routes.router)
api_router.include_router(jobs_routes.router)