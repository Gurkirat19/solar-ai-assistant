from sklearn.linear_model import LinearRegression
import numpy as np

X = np.array([[100], [150], [200]])
y = np.array([1200, 1800, 2400])

model = LinearRegression()

model.fit(X, y)

prediction = model.predict([[170]])

print(prediction)