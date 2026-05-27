function About() {

  return (

    <div className="page-container">

      <h1>About Us</h1>

      <p>
        Solar AI is an intelligent renewable
        energy platform that uses AI,
        computer vision and analytics to
        optimize rooftop solar installation.
      </p>

      <div className="about-grid">

        <div className="about-card">
          <h2>AI Analysis</h2>
          <p>
            OpenCV and YOLO powered rooftop analysis.
          </p>
        </div>

        <div className="about-card">
          <h2>Energy Prediction</h2>
          <p>
            Predict energy production and savings.
          </p>
        </div>

        <div className="about-card">
          <h2>Business Dashboard</h2>
          <p>
            Monitor installations and analytics.
          </p>
        </div>

      </div>

    </div>
  );
}

export default About;