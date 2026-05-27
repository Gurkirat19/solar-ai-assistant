import { useState } from "react";

import axios from "axios";

import EnergyChart from "../components/EnergyChart";

const API = import.meta.env.VITE_API_URL;

function Dashboard() {

  const [image, setImage] = useState(null);

  const [preview, setPreview] = useState(null);

  const [loading, setLoading] = useState(false);

  const [stats, setStats] = useState({
    roof_area: "--",
    solar_efficiency: "--",
    recommended_panels: "--",
    estimated_savings: "--",
    predicted_energy: "--"
  });

  const [analysis, setAnalysis] = useState(
    "Upload rooftop image for AI analysis."
  );

  const handleImage = (e) => {

    const file = e.target.files[0];

    if(file){

      setImage(file);

      setPreview(
        URL.createObjectURL(file)
      );
    }
  };

  const analyzeImage = async () => {

    if (!image) {

      alert("Please upload image");

      return;
    }

    const formData = new FormData();

    formData.append("image", image);

    setLoading(true);

    try {

      const response = await axios.post(
        `${API}/analyze`,
        formData
      );

      console.log("BACKEND RESPONSE:", response.data);

      setStats({

        roof_area:
          response.data.roof_area
          ? response.data.roof_area
          : "--",

        solar_efficiency:
          response.data.solar_efficiency
          ? response.data.solar_efficiency
          : "--",

        recommended_panels:
          response.data.recommended_panels
          ? response.data.recommended_panels
          : "--",

        estimated_savings:
          response.data.estimated_savings
          ? response.data.estimated_savings
          : "--",

        predicted_energy:
          response.data.predicted_energy
          ? response.data.predicted_energy
          : "--"

      });

      setAnalysis(
        `AI analysis completed successfully.
         Installation feasibility:
         ${response.data.installation_feasibility}`
      );

    } catch (error) {

      console.log(error);

      setAnalysis(
        "Backend connection failed."
      );
    }

    setLoading(false);
  };

  return (

    <div className="
    min-h-screen
    bg-[#040816]
    text-white
    p-10">

      <h1 className="
      text-6xl
      font-black
      mb-12
      bg-gradient-to-r
      from-cyan-400
      to-green-400
      text-transparent
      bg-clip-text">

        Solar Dashboard

      </h1>

      <div className="
      backdrop-blur-xl
      bg-white/5
      border
      border-white/10
      rounded-3xl
      p-10
      mb-10">

        <label className="
        block
        mb-6">

          <span className="
          mb-4
          block
          text-xl
          text-gray-300">

            Upload Rooftop Image

          </span>

          <input
            type="file"
            accept="image/*"
            onChange={handleImage}
            className="
            block
            w-full
            text-sm
            text-gray-300
            file:mr-4
            file:py-3
            file:px-6
            file:rounded-2xl
            file:border-0
            file:text-sm
            file:font-semibold
            file:bg-cyan-400
            file:text-black
            hover:file:bg-green-400"
          />

        </label>

        {
          preview &&
          <img
            src={preview}
            className="
            w-full
            max-w-2xl
            rounded-3xl
            mb-6"
          />
        }

        <button
          onClick={analyzeImage}
          className="
          px-8
          py-4
          rounded-2xl
          bg-gradient-to-r
          from-cyan-400
          to-green-400
          text-black
          font-bold
          hover:scale-105
          transition"
        >

          {
            loading
            ? "Analyzing..."
            : "Analyze Rooftop"
          }

        </button>

      </div>

      <div className="
      grid
      grid-cols-1
      md:grid-cols-2
      xl:grid-cols-5
      gap-6
      mb-10">

        <div className="
        backdrop-blur-xl
        bg-white/5
        border
        border-white/10
        rounded-3xl
        p-8">

          <h3 className="
          text-gray-400
          mb-3">

            Roof Area

          </h3>

          <p className="
          text-4xl
          font-bold
          text-cyan-400">

            {stats.roof_area}

          </p>

        </div>

        <div className="
        backdrop-blur-xl
        bg-white/5
        border
        border-white/10
        rounded-3xl
        p-8">

          <h3 className="
          text-gray-400
          mb-3">

            Efficiency

          </h3>

          <p className="
          text-4xl
          font-bold
          text-green-400">

            {stats.solar_efficiency}

          </p>

        </div>

        <div className="
        backdrop-blur-xl
        bg-white/5
        border
        border-white/10
        rounded-3xl
        p-8">

          <h3 className="
          text-gray-400
          mb-3">

            Panels

          </h3>

          <p className="
          text-4xl
          font-bold
          text-cyan-400">

            {stats.recommended_panels}

          </p>

        </div>

        <div className="
        backdrop-blur-xl
        bg-white/5
        border
        border-white/10
        rounded-3xl
        p-8">

          <h3 className="
          text-gray-400
          mb-3">

            Savings

          </h3>

          <p className="
          text-4xl
          font-bold
          text-green-400">

            {stats.estimated_savings}

          </p>

        </div>

        <div className="
        backdrop-blur-xl
        bg-white/5
        border
        border-white/10
        rounded-3xl
        p-8">

          <h3 className="
          text-gray-400
          mb-3">

            Energy

          </h3>

          <p className="
          text-4xl
          font-bold
          text-cyan-400">

            {stats.predicted_energy}

          </p>

        </div>

      </div>

      <div className="
      backdrop-blur-xl
      bg-white/5
      border
      border-white/10
      rounded-3xl
      p-10
      mb-10">

        <EnergyChart />

      </div>

      <div className="
      backdrop-blur-xl
      bg-white/5
      border
      border-white/10
      rounded-3xl
      p-10">

        <h2 className="
        text-3xl
        font-bold
        mb-5">

          AI Analysis

        </h2>

        <p className="text-gray-300">

          {analysis}

        </p>

      </div>

    </div>
  );
}

export default Dashboard;