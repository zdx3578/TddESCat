"""Generate previously absent features from first and second moments of residual signals.
Select jointly useful nonlinear directions on disjoint training blocks.
"""
import numpy as np


def center(array):
    return array-array.mean(axis=0,keepdims=True)


def unexplained(existing, targets, shrinkage):
    gram = existing.T@existing
    regularizer = np.eye(len(gram))*shrinkage*gram.trace()/len(gram)
    return targets-existing@np.linalg.solve(gram+regularizer,existing.T@targets)


def generate(hidden, current, signal, config):
    # All generators operate on this first training subset only.
    ridge = config["shrinkage"]
    states, old, gradients = map(center,(hidden,current,signal))
    unexplained_signal = unexplained(old,gradients,ridge)
    covariance = states.T@states/len(states)
    values, axes = np.linalg.eigh(covariance)
    whitening = (axes*(values+ridge*values.mean())**(-.5))@axes.T
    whitened = states@whitening
    first = np.linalg.svd(whitened.T@unexplained_signal,full_matrices=False)[0]
    proposed = [first]
    # A pure product can have no first-order correlation. Recover axes from
    # gradient-weighted second moments along data-driven signal directions.
    signal_axes = np.linalg.eigh(unexplained_signal.T@unexplained_signal)[1]
    chosen = signal_axes[:,-config["signal_axes"]:]
    for scalar_gradient in (unexplained_signal@chosen).T:
        values, directions = np.linalg.eigh(whitened.T@(whitened*scalar_gradient[:,None]))
        index = np.argsort(-abs(values))[:config["axes_per_moment"]]
        proposed.append(directions[:,index])
    directions = whitening@np.column_stack(proposed)
    directions /= np.std(states@directions,axis=0,keepdims=True)
    return np.column_stack((directions,-directions))


def score_matrices(hidden, current, signal, directions, centerpoint, config):
    # Project out the already trained nonlinear units before scoring.
    logits = (hidden-centerpoint)@directions
    activation = logits/(1+np.exp(-logits))
    joint = np.column_stack((activation,signal))
    residuals = unexplained(center(current),center(joint),config["shrinkage"])
    activated, error = np.split(residuals,[directions.shape[1]],axis=1)
    return activated.T@activated,activated.T@error


def select(observation, config):
    hidden, current, signal = (item.astype(np.float64) for item in observation)
    boundary = len(hidden)//2
    first = hidden[:boundary],current[:boundary],signal[:boundary]
    second = hidden[boundary:],current[boundary:],signal[boundary:]
    directions = generate(*first,config)
    centerpoint = first[0].mean(axis=0)
    folds = [score_matrices(*items,directions,centerpoint,config) for items in (first,second)]
    ridge = config["shrinkage"]
    chosen, criteria = [], []
    for _ in range(config["new_units"]):
        standardized = [alignment/np.sqrt(np.diag(gram)[:,None]+ridge*boundary) for gram,alignment in folds]
        gain = np.sum(standardized[0]*standardized[1],axis=1)/boundary
        gain[chosen] = -np.inf
        pick = int(gain.argmax())
        chosen.append(pick)
        criteria.append(float(gain[pick]))
        # Schur complement removes the part explained by the last selection.
        for gram,alignment in folds:
            column = gram[:,pick].copy()
            coefficient = column/(column[pick]+ridge*boundary)
            alignment -= coefficient[:,None]*alignment[pick].copy()
            gram -= np.outer(coefficient,column)
    selected = directions[:,chosen]
    second_order = sum(index%(directions.shape[1]//2) >= hidden.shape[1] for index in chosen)
    evidence = dict(first_score=criteria[0],last_score=criteria[-1],second_order_count=second_order,
                    positive_count=sum(value>0 for value in criteria))
    return selected,-centerpoint@selected,evidence
