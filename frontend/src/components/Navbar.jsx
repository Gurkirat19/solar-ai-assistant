import { Link } from "react-router-dom";
import { motion } from "framer-motion";

function Navbar(){

  return(

    <motion.nav
      initial={{y:-100}}
      animate={{y:0}}
      className="
      fixed
      top-0
      left-0
      w-full
      z-50
      backdrop-blur-xl
      bg-white/5
      border-b
      border-white/10
      px-10
      py-5
      flex
      justify-between
      items-center"
    >

      <h1 className="
      text-3xl
      font-bold
      bg-gradient-to-r
      from-cyan-400
      to-green-400
      text-transparent
      bg-clip-text">
        Solar AI
      </h1>

      <div className="flex gap-8 text-gray-300">

        <Link to="/">Home</Link>
        <Link to="/about">About</Link>
        <Link to="/dashboard">Dashboard</Link>
        <Link to="/login">Login</Link>

      </div>

    </motion.nav>
  )
}

export default Navbar;