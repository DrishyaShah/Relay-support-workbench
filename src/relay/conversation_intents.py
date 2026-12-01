"""Conservative, whole-message social replies. Never swallow a greeting plus a question."""
import re


def social_reply(question):
    normalized = ' '.join(re.findall(r'\w+', question.casefold()))
    greetings = {'hi', 'hello', 'hey', 'hi there', 'hello there', 'hey there',
                 'hi relay', 'hello relay', 'hey relay', 'good morning', 'good afternoon', 'good evening'}
    acknowledgements = {'thanks', 'thank you', 'thanks relay', 'thank you relay', 'thanks a lot',
                        'thank you so much', 'got it', 'okay thanks', 'ok thanks', 'cool thanks'}
    if normalized in greetings:
        answer = 'Hi! What would you like to understand about Relay?'
    elif normalized in {'how are you', 'how are you doing', 'hello how are you', 'hi how are you', 'can you help me'}:
        answer = 'I’m here to help you understand Relay. What would you like to ask?'
    elif normalized in acknowledgements:
        answer = 'You’re welcome! Ask me another question whenever you’re ready.'
    else:
        return None
    return {'outcome': 'conversational', 'answer': answer, 'sources': [], 'review': 'not_applicable'}
