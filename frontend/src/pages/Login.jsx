import { useState } from "react";
import axios from "axios";

function Login() {

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const login = async () => {

    try {

      const response = await axios.post(
        "http://127.0.0.1:5000/login",
        {
          email: email,
          password: password
        }
      );

      localStorage.setItem(
        "token",
        response.data.token
      );

      alert("Login Successful");

    } catch (error) {

      alert("Login Failed");
    }
  };

  return (

    <div className="min-h-screen flex justify-center items-center bg-[#040816] text-white">

      <div className="w-[400px] backdrop-blur-xl bg-white/5 border border-white/10 rounded-3xl p-10">

        <h1 className="text-4xl font-bold mb-8 text-center">

          Login

        </h1>

        <input
          type="email"
          placeholder="Email"
          onChange={(e) => setEmail(e.target.value)}
          className="w-full p-4 rounded-2xl bg-white/5 border border-white/10 mb-5"
        />

        <input
          type="password"
          placeholder="Password"
          onChange={(e) => setPassword(e.target.value)}
          className="w-full p-4 rounded-2xl bg-white/5 border border-white/10 mb-5"
        />

        <button
          onClick={login}
          className="w-full py-4 rounded-2xl bg-gradient-to-r from-cyan-400 to-green-400 text-black font-bold hover:scale-105 transition"
        >

          Login

        </button>

      </div>

    </div>
  );
}

export default Login;