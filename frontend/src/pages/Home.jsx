import { motion } from "framer-motion";

import { Link } from "react-router-dom";

function Home(){

  return(

    <div className="
    min-h-screen
    flex
    justify-center
    items-center
    relative
    overflow-hidden
    bg-[#040816]">

      <div className="
      absolute
      w-[500px]
      h-[500px]
      bg-cyan-500/20
      blur-[120px]
      rounded-full
      top-[-100px]
      left-[-100px]" />

      <div className="
      absolute
      w-[500px]
      h-[500px]
      bg-green-500/20
      blur-[120px]
      rounded-full
      bottom-[-100px]
      right-[-100px]" />

      <motion.div
        initial={{opacity:0,y:50}}
        animate={{opacity:1,y:0}}
        className="
        text-center
        z-10
        px-6"
      >

        <h1 className="
        text-7xl
        font-black
        leading-tight
        mb-6
        bg-gradient-to-r
        from-cyan-400
        to-green-400
        text-transparent
        bg-clip-text">

          AI Powered
          <br />
          Solar Intelligence

        </h1>

        <p className="
        text-gray-400
        text-xl
        max-w-3xl
        mx-auto
        mb-10">

          Smart rooftop analysis,
          AI predictions,
          weather optimization and
          business analytics for
          modern solar energy systems.

        </p>

        <div className="
        flex
        gap-6
        justify-center">

          <Link to="/dashboard">

            <button className="
            px-8
            py-4
            rounded-2xl
            bg-gradient-to-r
            from-cyan-400
            to-green-400
            text-black
            font-bold
            hover:scale-105
            transition">

              Launch Dashboard

            </button>

          </Link>

          <Link to="/about">

            <button className="
            px-8
            py-4
            rounded-2xl
            border
            border-white/10
            backdrop-blur-xl
            bg-white/5
            hover:bg-white/10
            transition">

              Learn More

            </button>

          </Link>

        </div>

      </motion.div>

    </div>
  )
}

export default Home;