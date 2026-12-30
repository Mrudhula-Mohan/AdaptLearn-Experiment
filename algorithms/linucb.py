import numpy as np


class LinUCB:

    def __init__(self, arms, context_dim, alpha=1.0):

        self.arms = arms
        self.context_dim = context_dim
        self.alpha = alpha

        self.A = {
            arm: np.identity(context_dim)
            for arm in arms
        }

        self.b = {
            arm: np.zeros(context_dim)
            for arm in arms
        }

    def select_action(self, context):

        context = np.array(context, dtype=float)

        best_arm = None
        highest_score = float("-inf")

        for arm in self.arms:

            A_inverse = np.linalg.inv(self.A[arm])

            theta = A_inverse @ self.b[arm]

            predicted_reward = theta @ context

            uncertainty = np.sqrt(
                context @ A_inverse @ context
            )

            score = predicted_reward + self.alpha * uncertainty

            if score > highest_score:

                highest_score = score
                best_arm = arm

        return best_arm

    def update(self, arm, context, reward):

        context = np.array(context, dtype=float)

        self.A[arm] += np.outer(context, context)

        self.b[arm] += reward * context

    def get_model_state(self):
        return {
            "A": {
                arm: self.A[arm].tolist()
                for arm in self.arms
            },
            "b": {
                arm: self.b[arm].tolist()
                for arm in self.arms
            }
        }

    def load_model_state(self, state):
        for arm in self.arms:
            self.A[arm] = np.array(
                state["A"][arm],
                dtype=float
            )

            self.b[arm] = np.array(
                state["b"][arm],
                dtype=float
            )