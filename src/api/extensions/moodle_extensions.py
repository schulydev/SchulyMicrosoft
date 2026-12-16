from src.api.di.service_collection import ServiceCollection
from src.application.abstractions.i_moodle_sign_in import IMoodleSignIn
from src.application.commands.sign_in_to_moodle_command import SignInToMoodleCommand, SignInToMoodleHandler
from src.infrastructure.moodle.moodle_sign_in_client import MoodleSignInClient


class MoodleExtensions:
    @staticmethod
    def add_moodle(services: ServiceCollection) -> ServiceCollection:
        services.add_singleton(IMoodleSignIn, MoodleSignInClient)
        services.add_handler(SignInToMoodleCommand, SignInToMoodleHandler)
        return services
